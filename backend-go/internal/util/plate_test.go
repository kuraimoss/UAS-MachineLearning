package util

import "testing"

func TestParsePlate(t *testing.T) {
	good := map[string]string{
		"BK 4272 AMQ": "BK 4272 AMQ", "bk4272amq": "BK 4272 AMQ", "b-1-a": "B 1 A", "AB 3512 XY": "AB 3512 XY", "B 1234": "B 1234",
	}
	for in, want := range good {
		parts, ok := ParsePlate(in)
		if !ok || FormatPlate(parts) != want {
			t.Errorf("ParsePlate(%q) = %+v, %v", in, parts, ok)
		}
	}
	for _, bad := range []string{"", "B", "1234", "BKA 1 A", "B 0123 A", "B 12345 A", "B 1 ABCD", "B 12; DROP", "B 1234 AAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAA"} {
		if parts, ok := ParsePlate(bad); ok {
			t.Errorf("ParsePlate(%q) seharusnya ditolak, dapat %+v", bad, parts)
		}
	}
}
