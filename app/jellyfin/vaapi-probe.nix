# app/jellyfin/vaapi-probe.nix — a one-off, started by hand: does VAAPI work inside Jellyfin's
# official image on msa2's iGPU? ([[jellyfin-docker]], [[docker-lane-migration]] session 1.) The
# cutover that moves Jellyfin into its pod deletes this file.
#
# WHY IT EXISTS. The pod era ran this very image (Docker Hub's 10.11.11, index aefb67e6…) as uid
# 1200 for two months and never turned VAAPI on (ADR-0040's 2026-08-31 amendment), so hardware
# transcoding inside it has never run on this silicon. This runs the image the pod will run, as
# the pod will run it — uid 1200, the render group, the iGPU's render node and nothing else, the
# library read-only, no network — and asks three things: what the VA driver offers (vainfo);
# whether it encodes H.264 and HEVC from a synthetic picture; and whether it transcodes a real
# library file on the GPU end to end (decode, scale, encode — a software decode would leave the
# frames in memory, where scale_vaapi refuses them). It also prints the R9700's power state
# before and after: a media server must not wake the 300 W card (ADR-0039's 2026-09-05
# amendment).
#
# The node is passed RESOLVED, at run time: `docker run --device` reads the by-path name's own
# colons as its separators (measured on msa2 2026-09-06, ADR-0083 §1). The pod names the by-path
# source in compose's long syntax, which carries the colons; that mapping is measured already.
#
# Run: `systemctl start jellyfin-vaapi-probe`; read: `journalctl -u jellyfin-vaapi-probe -b`.
# A part it could not read fails the unit — reset it after reading (`systemctl reset-failed`).
{ config, pkgs, ... }:

let
  image = import ./image.nix { inherit pkgs; };
  ref = "${image.imageName}:${image.imageTag}";
  igpu = "/dev/dri/by-path/pci-0000:01:00.0-render";
  cardState = "/sys/bus/pci/devices/${config.manamesh.gpu.dgpu.bdf}/power/runtime_status";
in
{
  systemd.services.jellyfin-vaapi-probe = {
    description = "One-off: VAAPI inside Jellyfin's official image, on the iGPU (started by hand)";
    requires = [ "docker.service" ];
    after = [ "docker.service" ];
    unitConfig.RequiresMountsFor = "/tank/media";
    path = [ pkgs.docker pkgs.coreutils pkgs.findutils ];
    serviceConfig = {
      Type = "oneshot";
      TimeoutStartSec = "15min";
    };
    script = ''
      card() { cat ${cardState} 2>/dev/null || echo unread; }
      echo "R9700 before: $(card)"
      dev=$(readlink -e ${igpu}) || { echo "probe: ${igpu} does not resolve — no iGPU render node" >&2; exit 1; }
      echo "iGPU: ${igpu} -> $dev"
      if docker image inspect -- ${ref} >/dev/null 2>&1; then
        echo "have ${ref}"
      else
        echo "loading ${ref}"
        docker load -i ${image}
      fi

      # The pod's shape for the app container, minus the mesh and the state tree.
      run() {
        docker run --rm --network none --user 1200:1200 --group-add 303 \
          --device "$dev:/dev/dri/renderD128:rw" \
          --mount type=bind,source=/tank/media,target=/media,readonly \
          --entrypoint "$1" ${ref} "''${@:2}"
      }
      ff=/usr/lib/jellyfin-ffmpeg
      fail=0

      echo "== vainfo"
      run $ff/vainfo --display drm --device /dev/dri/renderD128 || { echo "vainfo: FAILED"; fail=1; }

      for enc in h264_vaapi hevc_vaapi; do
        echo "== $enc, 10 s of a synthetic 1080p picture"
        if run $ff/ffmpeg -hide_banner -nostats -loglevel warning \
          -init_hw_device vaapi=va:/dev/dri/renderD128 -filter_hw_device va \
          -f lavfi -i testsrc2=size=1920x1080:rate=30 -t 10 \
          -vf format=nv12,hwupload -c:v "$enc" -f null -; then
          echo "$enc: ok"
        else
          echo "$enc: FAILED"; fail=1
        fi
      done

      sample=$(find /tank/media -type f \( -iname '*.mkv' -o -iname '*.mp4' -o -iname '*.webm' -o -iname '*.m4v' \) -print -quit) || sample=unread
      case "$sample" in
        unread) echo "library: unread — find failed under /tank/media"; fail=1 ;;
        "") echo "library: no video file under /tank/media — the real-file transcode is unread"; fail=1 ;;
        *)
          in="/media/''${sample#/tank/media/}"
          echo "== library file, decoded, scaled and encoded on the GPU: $in"
          run $ff/ffprobe -v error -select_streams v:0 \
            -show_entries stream=codec_name,profile,width,height,pix_fmt -of compact=p=0 "$in" \
            || { echo "ffprobe: FAILED"; fail=1; }
          if run $ff/ffmpeg -hide_banner -nostats -loglevel warning \
            -hwaccel vaapi -hwaccel_device /dev/dri/renderD128 -hwaccel_output_format vaapi \
            -t 10 -i "$in" -vf scale_vaapi=w=1280:h=720:format=nv12 -c:v h264_vaapi -an -f null -; then
            echo "library transcode: ok"
          else
            echo "library transcode: FAILED"; fail=1
          fi
          ;;
      esac

      echo "R9700 after: $(card)"
      if [ "$fail" -ne 0 ]; then
        echo "probe: at least one part FAILED or was unread — see above" >&2
        exit 1
      fi
      echo "probe: every part ran on the iGPU"
    '';
  };
}
