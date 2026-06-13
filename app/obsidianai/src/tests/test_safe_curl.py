"""Hermetic tests for safe_curl's pure security predicates.

NO network, NO subprocess: only the IP-classification, URL parsing, and
allowlist-matching functions — the SSRF guard that protects the estate
mesh from the agent's web research. The 100.64.0.0/10 block is
load-bearing on manamesh (the NetBird mesh / CGNAT range), so the
mesh-IP case below is a regression gate, not a nicety.
"""
import safe_curl


class TestIpIsBlocked:
    def test_blocks_netbird_mesh_cgnat(self):
        # 100.64.0.0/10 — the estate mesh. THE critical block.
        assert safe_curl._ip_is_blocked("100.64.0.1") is True
        assert safe_curl._ip_is_blocked("100.94.144.18") is True   # a real estate peer IP
        assert safe_curl._ip_is_blocked("100.127.255.254") is True

    def test_blocks_rfc1918_private(self):
        assert safe_curl._ip_is_blocked("10.0.0.1") is True
        assert safe_curl._ip_is_blocked("192.168.1.1") is True
        assert safe_curl._ip_is_blocked("172.16.0.1") is True

    def test_blocks_loopback(self):
        assert safe_curl._ip_is_blocked("127.0.0.1") is True
        assert safe_curl._ip_is_blocked("::1") is True

    def test_blocks_link_local(self):
        assert safe_curl._ip_is_blocked("169.254.0.1") is True

    def test_blocks_unparseable_fail_closed(self):
        assert safe_curl._ip_is_blocked("not-an-ip") is True
        assert safe_curl._ip_is_blocked("") is True

    def test_allows_public(self):
        # A handful of clearly-public addresses must pass.
        assert safe_curl._ip_is_blocked("1.1.1.1") is False
        assert safe_curl._ip_is_blocked("8.8.8.8") is False
        assert safe_curl._ip_is_blocked("93.184.216.34") is False   # example.com
        # Just OUTSIDE the CGNAT block (100.64.0.0/10 ends at 100.127.255.255).
        assert safe_curl._ip_is_blocked("100.128.0.1") is False
        assert safe_curl._ip_is_blocked("99.255.255.255") is False


class TestParseUrl:
    def test_rejects_non_http_scheme(self):
        for bad in ("file:///etc/passwd", "ftp://x/y", "gopher://h"):
            try:
                safe_curl.parse_url(bad)
                assert False, f"expected ValueError for {bad!r}"
            except ValueError:
                pass

    def test_rejects_userinfo(self):
        try:
            safe_curl.parse_url("https://user:pass@example.com/")
            assert False, "expected ValueError for userinfo"
        except ValueError:
            pass

    def test_rejects_non_ascii_host(self):
        try:
            safe_curl.parse_url("https://exämple.com/")
            assert False, "expected ValueError for non-ascii host"
        except ValueError:
            pass

    def test_default_ports_and_lowercasing(self):
        assert safe_curl.parse_url("https://Example.COM/path") == ("example.com", 443, "https")
        assert safe_curl.parse_url("http://example.com") == ("example.com", 80, "http")
        assert safe_curl.parse_url("https://example.com:8443/") == ("example.com", 8443, "https")


class TestMatchAllowlist:
    def test_exact_match(self):
        assert safe_curl.match_allowlist("example.com", ["example.com"]) is True
        assert safe_curl.match_allowlist("other.com", ["example.com"]) is False

    def test_wildcard_matches_subdomains_not_apex(self):
        entries = ["*.wikipedia.org"]
        assert safe_curl.match_allowlist("en.wikipedia.org", entries) is True
        assert safe_curl.match_allowlist("a.b.wikipedia.org", entries) is True
        # The apex itself must NOT match a *. wildcard.
        assert safe_curl.match_allowlist("wikipedia.org", entries) is False
