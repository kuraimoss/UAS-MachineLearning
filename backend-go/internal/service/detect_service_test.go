package service

import (
	"context"
	"errors"
	"net/http"
	"testing"
	"time"

	"plat-detection-system/backend-go/internal/engine"
	"plat-detection-system/backend-go/internal/errx"
	"plat-detection-system/backend-go/internal/samsat"
)

type fakeReader struct {
	result *engine.Result
	err    error
}

func (f fakeReader) Analyze(context.Context, string) (*engine.Result, error) { return f.result, f.err }

type fakeOffices map[string]*samsat.Office

func (f fakeOffices) Prepare() {}

func (f fakeOffices) Lookup(_ context.Context, prefix, _ string) (*samsat.Office, error) {
	if prefix == "D" {
		return nil, errors.New("putus")
	}
	return f[prefix], nil
}

func newService(r Reader, min float64) *DetectService {
	s := NewDetectService(r, fakeOffices{"BK": {Daerah: "Kota Medan", Provinsi: "Sumatera Utara", WilayahSamsat: "Samsat Medan", AlamatSamsat: "Jl. Contoh"}}, min)
	s.now = func() time.Time { return time.Date(2026, 12, 4, 10, 0, 0, 0, time.Local) }
	return s
}

func plate(prefix, number, suffix, color string) engine.Plate {
	return engine.Plate{
		Text: prefix + number + suffix, Prefix: prefix, Number: number, Suffix: suffix, Color: color,
		Confidence: 0.97, DetectionConfidence: 0.9, Crop: "AAAA",
		Characters:   []engine.Character{{Char: prefix[:1], Confidence: 0.99}},
		Alternatives: []string{prefix + number + "X", "???"},
	}
}

func TestDetectDescribesEveryPlate(t *testing.T) {
	first := plate("BK", "4272", "AMQ", "hitam")
	first.ValidUntil = &engine.ValidUntil{Month: 11, Year: 2026}
	second := plate("D", "1901", "TV", "kuning")
	second.ValidUntil = &engine.ValidUntil{Month: 12, Year: 2026}
	s := newService(fakeReader{result: &engine.Result{Plates: []engine.Plate{first, second}, Timings: map[string]int64{"read": 5}}}, 0)

	data, meta, err := s.Detect(context.Background(), "foto.jpg")
	if err != nil {
		t.Fatal(err)
	}
	p := data.Plate
	if p.Raw != "BK4272AMQ" || p.Formatted != "BK 4272 AMQ" || p.Components.Suffix != "AMQ" || p.Confidence != 0.97 {
		t.Errorf("kolom lama berubah: %+v", p)
	}
	if p.Area.Province != "Sumatera Utara" || p.Category.Code != "motor" || p.Type.Label != "Kendaraan pribadi (plat lama)" {
		t.Errorf("keterangan salah: %+v %+v %+v", p.Area, p.Category, p.Type)
	}
	if p.ValidUntil.Label != "November 2026" || !p.ValidUntil.Expired {
		t.Errorf("masa berlaku November 2026 seharusnya sudah lewat: %+v", p.ValidUntil)
	}
	if v := data.Plates[1].ValidUntil; v.Expired {
		t.Errorf("plat yang berlaku sampai bulan ini belum lewat: %+v", v)
	}
	if p.Crop != "data:image/jpeg;base64,AAAA" || len(p.Alternatives) != 1 || p.Alternatives[0] != "BK 4272 X" {
		t.Errorf("crop/alternatif salah: %q %v", p.Crop, p.Alternatives)
	}
	if data.VehicleRegion == nil || data.VehicleRegion.Daerah != "Kota Medan" || data.VehicleRegion.Source != samsat.Source {
		t.Errorf("wilayah = %+v", data.VehicleRegion)
	}
	if len(data.Plates) != 2 || data.Plates[1].VehicleRegion != nil || data.Plates[1].Area.Name != "Bandung Raya" {
		t.Errorf("plat kedua seharusnya tetap punya daerah walau Samsat gagal: %+v", data.Plates[1])
	}
	if meta.Timings["read"] != 5 || len(meta.Warnings) != 0 {
		t.Errorf("meta = %+v", meta)
	}
}

type steps []string

func (s *steps) Prepare() { *s = append(*s, "siapkan") }

func (s *steps) Analyze(context.Context, string) (*engine.Result, error) {
	*s = append(*s, "baca")
	return nil, engine.ErrDown
}

func (s *steps) Lookup(context.Context, string, string) (*samsat.Office, error) { return nil, nil }

func TestDetectPreparesTheLookupBeforeReading(t *testing.T) {
	var s steps
	_, _, _ = NewDetectService(&s, &s, 0).Detect(context.Background(), "foto.jpg")
	if len(s) != 2 || s[0] != "siapkan" || s[1] != "baca" {
		t.Fatalf("urutan = %v", s)
	}
}

func TestLookup(t *testing.T) {
	s := newService(fakeReader{}, 0)
	entry, _, err := s.Lookup(context.Background(), " bk-4272 amq ")
	if err != nil || entry.Formatted != "BK 4272 AMQ" || entry.VehicleRegion.Daerah != "Kota Medan" {
		t.Fatalf("entry = %+v, %v", entry, err)
	}
	for plate, want := range map[string]int{"": 400, "0123": 400, "BK0123A": 400, "XX 12 A": 404} {
		_, _, err := s.Lookup(context.Background(), plate)
		app, ok := errx.As(err)
		if !ok || app.HTTPStatus != want {
			t.Errorf("Lookup(%q) = %v, seharusnya HTTP %d", plate, err, want)
		}
	}
}

func TestReaderErrors(t *testing.T) {
	cases := []struct {
		err    error
		status int
		code   string
		reason string
	}{
		{&engine.DomainError{Code: "NO_PLATE", Message: "Plat tidak terdeteksi"}, http.StatusUnprocessableEntity, "INFERENCE_FAILED", "NO_PLATE"},
		{&engine.DomainError{Code: "INTERNAL_ERROR", Message: "x"}, http.StatusInternalServerError, "INFERENCE_FAILED", "INTERNAL_ERROR"},
		{engine.ErrBusy, http.StatusServiceUnavailable, "SERVER_BUSY", ""},
		{engine.ErrDown, http.StatusServiceUnavailable, "ENGINE_UNAVAILABLE", ""},
		{engine.ErrTimeout, http.StatusGatewayTimeout, "PYTHON_TIMEOUT", ""},
	}
	for _, c := range cases {
		_, _, err := newService(fakeReader{err: c.err}, 0).Detect(context.Background(), "x")
		app, ok := errx.As(err)
		if !ok || app.HTTPStatus != c.status || app.Code != c.code || app.Reason != c.reason {
			t.Errorf("%v => %+v", c.err, app)
		}
	}
	_, _, err := newService(fakeReader{result: &engine.Result{Plates: []engine.Plate{plate("BK", "1", "A", "putih")}}}, 0.95).Detect(context.Background(), "x")
	if app, _ := errx.As(err); app == nil || app.Code != "PLATE_CONFIDENCE_LOW" {
		t.Errorf("ambang minimum tidak dipakai: %v", err)
	}
}
