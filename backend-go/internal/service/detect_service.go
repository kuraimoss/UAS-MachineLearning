// Package service menyusun jawaban API dari mesin pembaca, data wilayah, dan Samsat.
package service

import (
	"context"
	"errors"
	"fmt"
	"net/http"
	"strings"
	"sync"
	"time"

	"plat-detection-system/backend-go/internal/engine"
	"plat-detection-system/backend-go/internal/errx"
	"plat-detection-system/backend-go/internal/httpapi"
	"plat-detection-system/backend-go/internal/model"
	"plat-detection-system/backend-go/internal/region"
	"plat-detection-system/backend-go/internal/samsat"
	"plat-detection-system/backend-go/internal/util"
)

// Reader membaca plat dari sebuah foto.
type Reader interface {
	Analyze(ctx context.Context, path string) (*engine.Result, error)
}

// OfficeFinder mencari kantor Samsat dari kode plat.
type OfficeFinder interface {
	Prepare()
	Lookup(ctx context.Context, prefix, suffix string) (*samsat.Office, error)
}

type DetectService struct {
	reader        Reader
	offices       OfficeFinder
	minConfidence float64
	now           func() time.Time
}

func NewDetectService(reader Reader, offices OfficeFinder, minConfidence float64) *DetectService {
	return &DetectService{reader: reader, offices: offices, minConfidence: minConfidence, now: time.Now}
}

// Detect membaca foto dan melengkapi tiap plat dengan wilayahnya.
func (s *DetectService) Detect(ctx context.Context, imagePath string) (model.DetectData, model.DetectMeta, error) {
	if s.offices != nil {
		s.offices.Prepare()
	}
	res, err := s.reader.Analyze(ctx, imagePath)
	if err != nil {
		return model.DetectData{}, model.DetectMeta{}, readerError(err)
	}
	if len(res.Plates) == 0 {
		return model.DetectData{}, model.DetectMeta{}, readerError(&engine.DomainError{Code: "NO_PLATE", Message: "Plat tidak terdeteksi"})
	}
	if s.minConfidence > 0 && res.Plates[0].DetectionConfidence < s.minConfidence {
		return model.DetectData{}, model.DetectMeta{}, errx.New("PLATE_CONFIDENCE_LOW", "confidence terlalu rendah", http.StatusUnprocessableEntity)
	}

	started := time.Now()
	entries := make([]model.PlateEntry, len(res.Plates))
	warnings := make([]string, len(res.Plates))
	var wg sync.WaitGroup
	for i, p := range res.Plates {
		entries[i].PlateInfo = s.describe(p)
		wg.Add(1)
		go func() {
			defer wg.Done()
			entries[i].VehicleRegion, warnings[i] = s.office(ctx, p.Prefix, p.Suffix)
		}()
	}
	wg.Wait()

	timings := map[string]int64{"queue": res.QueueMs, "region": time.Since(started).Milliseconds()}
	for k, v := range res.Timings {
		timings[k] = v
	}
	meta := model.DetectMeta{
		Model:   model.ModelMeta{YOLO: "YOLOv8n plat Indonesia", OCR: "CCT + YOLO11n karakter", Language: "id"},
		Timings: timings,
	}
	if warnings[0] != "" {
		meta.Warnings = append(meta.Warnings, warnings[0])
	}
	return model.DetectData{
		Plate:         entries[0].PlateInfo,
		VehicleRegion: entries[0].VehicleRegion,
		Plates:        entries,
		Image:         model.ImageInfo{Width: res.Image.Width, Height: res.Image.Height},
	}, meta, nil
}

// Lookup menjawab wilayah dari nomor plat yang diketik, tanpa foto.
func (s *DetectService) Lookup(ctx context.Context, plate string) (model.PlateEntry, []string, error) {
	parts, ok := util.ParsePlate(plate)
	if !ok {
		return model.PlateEntry{}, nil, errx.New("INVALID_PLATE", "Format plat belum benar. Contoh: BK 4272 AMQ", http.StatusBadRequest)
	}
	entry := model.PlateEntry{PlateInfo: s.identify(parts)}
	if entry.Area == nil {
		return model.PlateEntry{}, nil, errx.New("UNKNOWN_AREA", fmt.Sprintf("Kode wilayah %s tidak terdaftar", parts.Prefix), http.StatusNotFound)
	}
	entry.Confidence = 1
	office, warning := s.office(ctx, parts.Prefix, parts.Suffix)
	entry.VehicleRegion = office
	if warning != "" {
		return entry, []string{warning}, nil
	}
	return entry, nil, nil
}

func (s *DetectService) identify(parts model.PlateComponents) model.PlateInfo {
	info := model.PlateInfo{Raw: parts.Prefix + parts.Number + parts.Suffix, Formatted: util.FormatPlate(parts), Components: parts}
	if a, ok := region.Find(parts.Prefix); ok {
		info.Area = &model.Area{Code: a.Code, Name: a.Name, Province: a.Province, Covers: a.Covers, Island: a.Island}
	}
	if c, ok := region.GuessCategory(parts.Prefix, parts.Number); ok {
		info.Category = &model.Category{Code: c.Code, Label: c.Label}
	}
	return info
}

func (s *DetectService) describe(p engine.Plate) model.PlateInfo {
	info := s.identify(model.PlateComponents{Prefix: p.Prefix, Number: p.Number, Suffix: p.Suffix})
	info.Confidence = p.Confidence
	info.DetectionConfidence = p.DetectionConfidence
	info.Polygon = p.Polygon
	for _, c := range p.Characters {
		info.Characters = append(info.Characters, model.Character{Char: c.Char, Confidence: c.Confidence})
	}
	for _, alt := range p.Alternatives {
		if parts, ok := util.ParsePlate(alt); ok {
			info.Alternatives = append(info.Alternatives, util.FormatPlate(parts))
		}
	}
	if label, ok := colorLabels[p.Color]; ok {
		info.Type = &model.PlateType{Color: p.Color, Label: label, Electric: p.Electric}
	}
	if v := p.ValidUntil; v != nil && v.Month >= 1 && v.Month <= 12 {
		end := time.Date(v.Year, time.Month(v.Month)+1, 1, 0, 0, 0, 0, time.Local)
		info.ValidUntil = &model.ValidUntil{
			Month: v.Month, Year: v.Year, Label: fmt.Sprintf("%s %d", months[v.Month-1], v.Year), Expired: !s.now().Before(end),
		}
	}
	if p.Crop != "" {
		info.Crop = "data:image/jpeg;base64," + p.Crop
	}
	return info
}

var colorLabels = map[string]string{
	"putih":  "Kendaraan pribadi",
	"hitam":  "Kendaraan pribadi (plat lama)",
	"kuning": "Angkutan umum atau niaga",
	"merah":  "Kendaraan dinas pemerintah",
	"hijau":  "Kawasan perdagangan bebas",
}

var months = [...]string{"Januari", "Februari", "Maret", "April", "Mei", "Juni", "Juli", "Agustus", "September", "Oktober", "November", "Desember"}

func (s *DetectService) office(ctx context.Context, prefix, suffix string) (*model.VehicleRegion, string) {
	if s.offices == nil {
		return nil, "vehicle_region service not configured"
	}
	office, err := s.offices.Lookup(ctx, prefix, suffix)
	if err != nil {
		httpapi.Logger(ctx).Warn("lookup samsat gagal", "error", err.Error())
		return nil, "vehicle_region lookup failed"
	}
	if office == nil {
		return nil, "vehicle_region not found"
	}
	return &model.VehicleRegion{
		Daerah: office.Daerah, Provinsi: office.Provinsi, WilayahSamsat: office.WilayahSamsat,
		AlamatSamsat: office.AlamatSamsat, Source: samsat.Source,
	}, ""
}

var hints = map[string]string{
	"NO_PLATE":       "Coba foto lebih dekat, pastikan plat terlihat utuh dan tidak tertutup.",
	"UNREADABLE":     "Plat terlihat, tetapi tulisannya belum terbaca. Coba foto yang lebih tajam atau lebih terang. Plat TNI, Polri, dan diplomatik belum didukung.",
	"BAD_IMAGE":      "Pakai foto JPG, PNG, atau WebP yang bisa dibuka seperti biasa.",
	"IMAGE_TOO_BIG":  "Kecilkan ukuran foto, lalu coba lagi.",
	"INTERNAL_ERROR": "Coba lagi sebentar lagi.",
}

func readerError(err error) error {
	var domain *engine.DomainError
	switch {
	case errors.As(err, &domain):
		status := http.StatusUnprocessableEntity
		if domain.Code == "INTERNAL_ERROR" {
			status = http.StatusInternalServerError
		}
		app := errx.New("INFERENCE_FAILED", domain.Message, status)
		app.Reason, app.Hint = domain.Code, hints[domain.Code]
		return app
	case errors.Is(err, engine.ErrBusy):
		app := errx.Wrap(err, "SERVER_BUSY", "Antrean sedang penuh", http.StatusServiceUnavailable)
		app.Hint, app.RetryAfter = "Tunggu beberapa detik, lalu kirim lagi.", 5
		return app
	case errors.Is(err, engine.ErrTimeout):
		return errx.Wrap(err, "PYTHON_TIMEOUT", "Pembacaan terlalu lama dan dihentikan", http.StatusGatewayTimeout)
	case errors.Is(err, engine.ErrDown):
		app := errx.Wrap(err, "ENGINE_UNAVAILABLE", "Mesin pembaca sedang dinyalakan", http.StatusServiceUnavailable)
		app.Hint, app.RetryAfter = "Biasanya siap dalam beberapa detik.", 10
		return app
	case errors.Is(err, context.Canceled):
		return errx.Wrap(err, "CLIENT_CLOSED", "Permintaan dibatalkan", 499)
	default:
		return errx.Wrap(err, "INTERNAL_ERROR", strings.TrimSpace("Terjadi kesalahan di server"), http.StatusInternalServerError)
	}
}
