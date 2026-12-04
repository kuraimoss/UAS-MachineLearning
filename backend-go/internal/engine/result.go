package engine

// Result adalah balasan worker Python untuk satu foto.
type Result struct {
	Image   Image            `json:"image"`
	Plates  []Plate          `json:"plates"`
	Timings map[string]int64 `json:"timings_ms"`
	QueueMs int64            `json:"-"`
}

type Image struct {
	Width  int `json:"width"`
	Height int `json:"height"`
}

// Plate adalah satu plat yang ditemukan. Urutan pertama adalah plat utama.
type Plate struct {
	Text                string       `json:"text"`
	Prefix              string       `json:"prefix"`
	Number              string       `json:"number"`
	Suffix              string       `json:"suffix"`
	Confidence          float64      `json:"confidence"`
	DetectionConfidence float64      `json:"detection_confidence"`
	Characters          []Character  `json:"characters"`
	Alternatives        []string     `json:"alternatives"`
	Polygon             [][2]float64 `json:"polygon"` // 0..1 terhadap ukuran foto
	Color               string       `json:"color"`   // putih, hitam, kuning, merah, hijau
	Electric            bool         `json:"electric"`
	ValidUntil          *ValidUntil  `json:"valid_until"`
	Crop                string       `json:"crop"` // JPEG base64 plat yang sudah diluruskan
}

type Character struct {
	Char       string  `json:"char"`
	Confidence float64 `json:"confidence"`
}

// ValidUntil adalah bulan dan tahun yang tercetak di bawah nomor plat.
type ValidUntil struct {
	Month int `json:"month"`
	Year  int `json:"year"`
}
