package region

import (
	"os"
	"regexp"
	"sort"
	"strings"
	"testing"
)

func TestAreasComplete(t *testing.T) {
	if got := len(All()); got != 61 {
		t.Fatalf("jumlah kode wilayah = %d, seharusnya 61", got)
	}
	for _, a := range All() {
		if a.Name == "" || a.Province == "" || len(a.Covers) == 0 || a.Island == "" {
			t.Errorf("data %s belum lengkap: %+v", a.Code, a)
		}
		// Indonesia membentang kira-kira 95-141 BT dan 6 LU-11 LS.
		if a.Lon < 95 || a.Lon > 141.1 || a.Lat < -11 || a.Lat > 6 {
			t.Errorf("koordinat %s di luar Indonesia: %v, %v", a.Code, a.Lat, a.Lon)
		}
	}
}

// Pembaca plat (Python) memakai daftar kode yang sama sebagai aturan bacaan.
func TestSameCodesAsReader(t *testing.T) {
	src, err := os.ReadFile("../../../backend-python/plat/grammar.py")
	if err != nil {
		t.Skip("backend-python tidak tersedia:", err)
	}
	text := string(src)
	start := strings.Index(text, "AREA_CODES = frozenset")
	end := strings.Index(text, "PLATE_RE")
	var codes []string
	for _, m := range regexp.MustCompile(`"([A-Z ]+)"`).FindAllStringSubmatch(text[start:end], -1) {
		codes = append(codes, strings.Fields(m[1])...)
	}
	sort.Strings(codes)
	if got, want := strings.Join(codes, " "), strings.Join(Codes(), " "); got != want {
		t.Fatalf("daftar kode berbeda\npython: %s\ngo    : %s", got, want)
	}
}

func TestFind(t *testing.T) {
	if a, ok := Find(" bk "); !ok || a.Province != "Sumatera Utara" {
		t.Fatalf("Find(bk) = %+v, %v", a, ok)
	}
	if _, ok := Find("XX"); ok {
		t.Fatal("kode XX seharusnya tidak dikenal")
	}
}

func TestGuessCategory(t *testing.T) {
	cases := []struct{ prefix, number, want string }{
		{"BK", "1234", "mobil"},
		{"BK", "4272", "motor"},
		{"D", "7001", "bus"},
		{"L", "9120", "barang"},
		{"B", "2678", "mobil"},
		{"B", "8100", "mobil"},
		{"B", "3500", "motor"},
		{"b", "7310", "bus"},
		{"B", "9906", "barang"},
	}
	for _, c := range cases {
		if got, ok := GuessCategory(c.prefix, c.number); !ok || got.Code != c.want {
			t.Errorf("GuessCategory(%s, %s) = %q, seharusnya %q", c.prefix, c.number, got.Code, c.want)
		}
	}
	for _, bad := range []string{"", "0", "12345", "12A"} {
		if _, ok := GuessCategory("B", bad); ok {
			t.Errorf("nomor %q seharusnya ditolak", bad)
		}
	}
}
