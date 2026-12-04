// Package model berisi bentuk JSON yang dikirim API.
// Kolom yang sudah ada sejak versi pertama tidak berganti nama, supaya aplikasi
// yang sudah memakainya (misalnya Flutter) tetap jalan.
package model

type DetectData struct {
	Plate         PlateInfo      `json:"plate"`
	VehicleRegion *VehicleRegion `json:"vehicle_region,omitempty"`
	Plates        []PlateEntry   `json:"plates"`
	Image         ImageInfo      `json:"image"`
}

// PlateEntry memuat tiap plat pada foto beserta wilayahnya.
type PlateEntry struct {
	PlateInfo
	VehicleRegion *VehicleRegion `json:"vehicle_region,omitempty"`
}

type ImageInfo struct {
	Width  int `json:"width"`
	Height int `json:"height"`
}

type PlateInfo struct {
	Raw                 string          `json:"raw"`
	Formatted           string          `json:"formatted"`
	Confidence          float64         `json:"confidence"`
	DetectionConfidence float64         `json:"detection_confidence,omitempty"`
	Components          PlateComponents `json:"components"`
	Characters          []Character     `json:"characters,omitempty"`
	Alternatives        []string        `json:"alternatives,omitempty"`
	Area                *Area           `json:"area,omitempty"`
	Type                *PlateType      `json:"type,omitempty"`
	Category            *Category       `json:"category,omitempty"`
	ValidUntil          *ValidUntil     `json:"valid_until,omitempty"`
	Polygon             [][2]float64    `json:"polygon,omitempty"`
	Crop                string          `json:"crop,omitempty"`
}

type PlateComponents struct {
	Prefix string `json:"prefix"`
	Number string `json:"number"`
	Suffix string `json:"suffix"`
}

type Character struct {
	Char       string  `json:"char"`
	Confidence float64 `json:"confidence"`
}

// Area adalah wilayah menurut kode depan plat. Selalu tersedia tanpa internet.
type Area struct {
	Code     string   `json:"code"`
	Name     string   `json:"name"`
	Province string   `json:"province"`
	Covers   []string `json:"covers"`
	Island   string   `json:"island"`
}

type PlateType struct {
	Color    string `json:"color"`
	Label    string `json:"label"`
	Electric bool   `json:"electric"`
}

// Category adalah perkiraan jenis kendaraan dari rentang nomornya.
type Category struct {
	Code  string `json:"code"`
	Label string `json:"label"`
}

type ValidUntil struct {
	Month   int    `json:"month"`
	Year    int    `json:"year"`
	Label   string `json:"label"`
	Expired bool   `json:"expired"`
}

type VehicleRegion struct {
	Daerah        string `json:"daerah"`
	Provinsi      string `json:"provinsi"`
	WilayahSamsat string `json:"wilayah_samsat"`
	AlamatSamsat  string `json:"alamat_samsat"`
	Source        string `json:"source"`
}

type DetectMeta struct {
	Model    ModelMeta        `json:"model"`
	Timings  map[string]int64 `json:"timings_ms,omitempty"`
	Warnings []string         `json:"warnings,omitempty"`
}

type ModelMeta struct {
	YOLO     string `json:"yolo"`
	OCR      string `json:"ocr"`
	Language string `json:"language"`
}
