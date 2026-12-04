package httpapi

import (
	"net"
	"net/http"
	"net/netip"
	"sync"
	"time"

	"plat-detection-system/backend-go/internal/errx"
)

// RateLimiter membatasi permintaan per alamat dengan token bucket: boleh kirim
// beruntun sampai `burst`, lalu terisi lagi secara bertahap.
type RateLimiter struct {
	perSecond float64
	burst     float64
	now       func() time.Time

	mu      sync.Mutex
	buckets map[netip.Prefix]*bucket
	swept   time.Time
}

type bucket struct {
	tokens float64
	seen   time.Time
}

func NewRateLimiter(perMinute, burst int) *RateLimiter {
	return &RateLimiter{perSecond: float64(perMinute) / 60, burst: float64(burst), now: time.Now, buckets: map[netip.Prefix]*bucket{}}
}

func (l *RateLimiter) allow(key netip.Prefix) bool {
	l.mu.Lock()
	defer l.mu.Unlock()
	now := l.now()
	if now.Sub(l.swept) > time.Minute {
		for k, b := range l.buckets {
			if now.Sub(b.seen).Seconds()*l.perSecond >= l.burst {
				delete(l.buckets, k)
			}
		}
		l.swept = now
	}
	b, ok := l.buckets[key]
	if !ok {
		b = &bucket{tokens: l.burst}
		l.buckets[key] = b
	} else {
		b.tokens = min(l.burst, b.tokens+now.Sub(b.seen).Seconds()*l.perSecond)
	}
	b.seen = now
	if b.tokens < 1 {
		return false
	}
	b.tokens--
	return true
}

// Limit menolak permintaan yang melewati jatah. Nilai perMinute 0 berarti tanpa batas.
func (l *RateLimiter) Limit(next http.HandlerFunc) http.HandlerFunc {
	if l.perSecond <= 0 {
		return next
	}
	return func(w http.ResponseWriter, r *http.Request) {
		if !l.allow(clientKey(r)) {
			err := errx.New("RATE_LIMITED", "Terlalu banyak permintaan", http.StatusTooManyRequests)
			err.Hint, err.RetryAfter = "Tunggu sebentar, lalu coba lagi.", 10
			WriteError(w, r.Context(), time.Now(), err)
			return
		}
		next(w, r)
	}
}

// clientKey memakai alamat yang dilaporkan Cloudflare atau Nginx hanya kalau
// permintaan datang dari mesin ini sendiri; selain itu header tersebut bisa dipalsukan.
func clientKey(r *http.Request) netip.Prefix {
	host, _, err := net.SplitHostPort(r.RemoteAddr)
	if err != nil {
		host = r.RemoteAddr
	}
	addr, _ := netip.ParseAddr(host)
	if addr.Unmap().IsLoopback() {
		for _, header := range []string{"CF-Connecting-IP", "X-Real-IP"} {
			if real, err := netip.ParseAddr(r.Header.Get(header)); err == nil {
				addr = real
				break
			}
		}
	}
	addr = addr.Unmap().WithZone("")
	bits := 32
	if addr.Is6() {
		bits = 64 // satu pelanggan IPv6 biasanya memegang seluruh /64
	}
	prefix, _ := addr.Prefix(bits)
	return prefix
}
