package httpapi

import (
	"net/http"
	"net/http/httptest"
	"testing"
	"time"
)

func request(remote, cf string) *http.Request {
	r := httptest.NewRequest(http.MethodPost, "/detect", nil)
	r.RemoteAddr = remote
	if cf != "" {
		r.Header.Set("CF-Connecting-IP", cf)
	}
	return r
}

func TestRateLimiterRefills(t *testing.T) {
	now := time.Now()
	l := NewRateLimiter(60, 3)
	l.now = func() time.Time { return now }
	calls := 0
	h := l.Limit(func(w http.ResponseWriter, _ *http.Request) { calls++ })
	send := func(remote, cf string) int {
		w := httptest.NewRecorder()
		h(w, request(remote, cf))
		return w.Code
	}
	for i := range 3 {
		if code := send("203.0.113.5:1000", ""); code != http.StatusOK {
			t.Fatalf("permintaan %d ditolak: %d", i, code)
		}
	}
	if code := send("203.0.113.5:2000", ""); code != http.StatusTooManyRequests {
		t.Fatalf("permintaan keempat = %d, seharusnya 429", code)
	}
	if code := send("203.0.113.6:1000", ""); code != http.StatusOK {
		t.Fatalf("alamat lain ikut terkena batas: %d", code)
	}
	now = now.Add(time.Second)
	if code := send("203.0.113.5:1000", ""); code != http.StatusOK {
		t.Fatalf("jatah seharusnya terisi lagi: %d", code)
	}
	now = now.Add(10 * time.Minute)
	send("203.0.113.9:1", "")
	if len(l.buckets) != 1 {
		t.Errorf("catatan lama tidak dibersihkan: %d", len(l.buckets))
	}
	if calls != 6 {
		t.Errorf("diteruskan %d kali, seharusnya 6", calls)
	}
}

func TestClientKeyTrustsCloudflareOnlyFromLoopback(t *testing.T) {
	cases := []struct{ remote, cf, want string }{
		{"127.0.0.1:5000", "198.51.100.7", "198.51.100.7/32"},
		{"[::1]:5000", "2001:db8:1:2:3:4:5:6", "2001:db8:1:2::/64"},
		{"203.0.113.5:1000", "198.51.100.7", "203.0.113.5/32"}, // header palsu dari luar
		{"127.0.0.1:5000", "bukan-ip", "127.0.0.1/32"},
		{"[::ffff:203.0.113.5]:1", "", "203.0.113.5/32"},
	}
	for _, c := range cases {
		if got := clientKey(request(c.remote, c.cf)).String(); got != c.want {
			t.Errorf("clientKey(%s, %q) = %s, seharusnya %s", c.remote, c.cf, got, c.want)
		}
	}
}

func TestClientKeyBehindNginx(t *testing.T) {
	r := request("127.0.0.1:5000", "")
	r.Header.Set("X-Real-IP", "198.51.100.9")
	if got := clientKey(r).String(); got != "198.51.100.9/32" {
		t.Errorf("X-Real-IP dari Nginx = %s", got)
	}
	r.Header.Set("CF-Connecting-IP", "198.51.100.7") // pengunjung memalsukan X-Real-IP lewat Cloudflare
	if got := clientKey(r).String(); got != "198.51.100.7/32" {
		t.Errorf("alamat dari Cloudflare harus menang: %s", got)
	}
}

func TestRequestIDFromHeader(t *testing.T) {
	for id, want := range map[string]string{"abc-123_X.y": "abc-123_X.y", "a b": "", "x\"y": "", "a\nb": ""} {
		r := httptest.NewRequest(http.MethodGet, "/", nil)
		r.Header["X-Request-Id"] = []string{id}
		if got := RequestIDFromHeader(r); got != want {
			t.Errorf("id %q => %q, seharusnya %q", id, got, want)
		}
	}
}
