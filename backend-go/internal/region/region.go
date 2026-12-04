// Package region menjawab "plat ini dari mana?" tanpa bergantung pada layanan luar.
package region

import (
	_ "embed"
	"encoding/json"
	"sort"
	"strconv"
	"strings"
)

//go:embed kode_wilayah.json
var raw []byte

// Area adalah satu kode wilayah plat, misalnya BK atau D.
type Area struct {
	Code     string   `json:"kode"`
	Name     string   `json:"nama"`
	Province string   `json:"provinsi"`
	Covers   []string `json:"cakupan"`
	Island   string   `json:"pulau"`
	Lat      float64  `json:"lat"`
	Lon      float64  `json:"lon"`
}

var (
	areas  []Area
	byCode = map[string]Area{}
)

func init() {
	if err := json.Unmarshal(raw, &areas); err != nil {
		panic("kode_wilayah.json rusak: " + err.Error())
	}
	for _, a := range areas {
		byCode[a.Code] = a
	}
}

// All mengembalikan salinan seluruh kode wilayah.
func All() []Area { return append([]Area(nil), areas...) }

// Find mencari kode wilayah; ok bernilai false kalau kodenya tidak dikenal.
func Find(code string) (Area, bool) {
	a, ok := byCode[strings.ToUpper(strings.TrimSpace(code))]
	return a, ok
}

// Codes mengembalikan semua kode, terurut.
func Codes() []string {
	out := make([]string, 0, len(areas))
	for _, a := range areas {
		out = append(out, a.Code)
	}
	sort.Strings(out)
	return out
}

// Category adalah perkiraan jenis kendaraan dari rentang nomornya.
type Category struct {
	Code  string `json:"code"`
	Label string `json:"label"`
}

// GuessCategory menebak jenis kendaraan dari nomor urut pendaftaran.
// Rentangnya mengikuti Peraturan Kapolri Nomor 7 Tahun 2021; kode B memakai
// pembagian sendiri. Hasilnya perkiraan, bukan data kendaraan yang sebenarnya.
func GuessCategory(prefix, number string) (Category, bool) {
	n, err := strconv.Atoi(number)
	if err != nil || n < 1 || n > 9999 {
		return Category{}, false
	}
	car := Category{"mobil", "Mobil penumpang"}
	bike := Category{"motor", "Sepeda motor"}
	bus := Category{"bus", "Bus"}
	truck := Category{"barang", "Pikap atau truk"}

	if strings.EqualFold(prefix, "B") {
		switch {
		case n < 3000, n >= 8000 && n < 9000:
			return car, true
		case n < 7000:
			return bike, true
		case n < 8000:
			return bus, true
		default:
			return truck, true
		}
	}
	switch {
	case n < 2000:
		return car, true
	case n < 7000:
		return bike, true
	case n < 8000:
		return bus, true
	default:
		return truck, true
	}
}
