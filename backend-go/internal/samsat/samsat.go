// Package samsat mencari kantor Samsat dari kode plat lewat data samsat.info.
//
// Yang dikirim keluar hanya kode wilayah dan satu huruf seri (misalnya BK dan A),
// bukan nomor plat lengkap. Hasilnya disimpan di memori karena jarang berubah.
package samsat

import (
	"context"
	"encoding/json"
	"errors"
	"fmt"
	"io"
	"net/http"
	"net/url"
	"strings"
	"sync"
	"time"
)

const (
	Source  = "https://samsat.info"
	hitTTL  = 24 * time.Hour
	missTTL = time.Hour
)

// Office adalah kantor Samsat tempat kendaraan terdaftar.
type Office struct {
	Daerah        string
	Provinsi      string
	WilayahSamsat string
	AlamatSamsat  string
}

type Client struct {
	baseURL string
	apiKey  string
	http    *http.Client
	now     func() time.Time

	mu    sync.Mutex
	cache map[string]entry
}

type entry struct {
	office  *Office // nil berarti tidak terdaftar di samsat.info
	expires time.Time
}

func New(baseURL, apiKey string, timeout time.Duration) *Client {
	return &Client{
		baseURL: strings.TrimRight(baseURL, "/"), apiKey: apiKey,
		http: &http.Client{Timeout: timeout}, now: time.Now, cache: map[string]entry{},
	}
}

// Lookup mengembalikan nil tanpa error kalau wilayahnya tidak ada di samsat.info.
func (c *Client) Lookup(ctx context.Context, prefix, suffix string) (*Office, error) {
	prefix, suffix = strings.ToUpper(prefix), strings.ToUpper(suffix)
	letter := seriesLetter(prefix, suffix)
	if prefix == "" || letter == "" {
		return nil, nil
	}
	key := prefix + "/" + letter

	c.mu.Lock()
	cached, ok := c.cache[key]
	c.mu.Unlock()
	if ok && c.now().Before(cached.expires) {
		return cached.office, nil
	}

	office, err := c.fetch(ctx, prefix, letter)
	if err != nil {
		if ok {
			return cached.office, nil // data lama lebih berguna daripada kosong
		}
		return nil, err
	}
	ttl := hitTTL
	if office == nil {
		ttl = missTTL
	}
	c.mu.Lock()
	c.cache[key] = entry{office, c.now().Add(ttl)}
	c.mu.Unlock()
	return office, nil
}

func (c *Client) fetch(ctx context.Context, prefix, letter string) (*Office, error) {
	target := c.baseURL + "/nopol/" + url.PathEscape(prefix) + "/belakang/" + url.PathEscape(letter)
	req, err := http.NewRequestWithContext(ctx, http.MethodGet, target, nil)
	if err != nil {
		return nil, err
	}
	req.Header.Set("User-Agent", "plat-detection/2.0")
	if c.apiKey != "" {
		req.Header.Set("X-Goog-Api-Key", c.apiKey)
	}
	resp, err := c.http.Do(req)
	if err != nil {
		return nil, err
	}
	defer resp.Body.Close()
	if resp.StatusCode == http.StatusNotFound {
		return nil, nil
	}
	if resp.StatusCode != http.StatusOK {
		return nil, fmt.Errorf("samsat.info membalas status %d", resp.StatusCode)
	}

	var doc struct {
		Fields map[string]struct {
			StringValue string `json:"stringValue"`
		} `json:"fields"`
	}
	if err := json.NewDecoder(io.LimitReader(resp.Body, 1<<20)).Decode(&doc); err != nil {
		return nil, errors.New("balasan samsat.info tidak bisa dibaca")
	}
	get := func(name string) string { return strings.TrimSpace(doc.Fields[name].StringValue) }
	office := &Office{
		Daerah:        get("Daerah"),
		Provinsi:      strings.TrimSpace(strings.TrimPrefix(get("Provinsi"), "Provinsi ")),
		WilayahSamsat: get("Samsat"),
		AlamatSamsat:  get("Alamat"),
	}
	if *office == (Office{}) {
		return nil, nil
	}
	return office, nil
}

// lastLetter memuat kode wilayah yang daerahnya ditentukan huruf seri terakhir;
// selain itu ditentukan huruf seri pertama.
var lastLetter = map[string]bool{"G": true, "H": true, "K": true, "R": true, "AA": true, "AD": true, "DT": true}

func seriesLetter(prefix, suffix string) string {
	if suffix == "" {
		return ""
	}
	if lastLetter[prefix] {
		return suffix[len(suffix)-1:]
	}
	return suffix[:1]
}
