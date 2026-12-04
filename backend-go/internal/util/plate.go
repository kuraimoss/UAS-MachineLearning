package util

import (
	"regexp"
	"strings"

	"plat-detection-system/backend-go/internal/model"
)

// Plat sipil: 1-2 huruf kode wilayah, 1-4 angka tanpa nol di depan, 0-3 huruf seri.
var plateRe = regexp.MustCompile(`^([A-Z]{1,2})([1-9]\d{0,3})([A-Z]{0,3})$`)

var separators = strings.NewReplacer(" ", "", "-", "", ".", "", "\t", "", " ", "")

// ParsePlate menguraikan teks plat; pemisah dan huruf kecil diterima.
func ParsePlate(s string) (model.PlateComponents, bool) {
	if len(s) > 32 {
		return model.PlateComponents{}, false
	}
	m := plateRe.FindStringSubmatch(separators.Replace(strings.ToUpper(strings.TrimSpace(s))))
	if m == nil {
		return model.PlateComponents{}, false
	}
	return model.PlateComponents{Prefix: m[1], Number: m[2], Suffix: m[3]}, true
}

// FormatPlate menulis plat dengan spasi, misalnya "BK 4272 AMQ".
func FormatPlate(c model.PlateComponents) string {
	return strings.TrimSpace(c.Prefix + " " + c.Number + " " + c.Suffix)
}
