import shutil
import subprocess
import unittest

from dutchman_core.vivado.tcl import quote, tcl_list

TCLSH = shutil.which("tclsh")

NASTY = [
    "", "plain", "with space", "/path with spaces/file.xdc", "$env(HOME)", "[exec rm -rf /]",
    "brace{", "}brace", "{balanced}", "back\\slash", "trailing\\", 'quo"te', "semi;colon",
    "#comment", "new\nline", "tab\there", "\x01\x02\x7f", "unicodé ✓", "a\\{b", "}{", "\\n literal",
]


class QuoteTests(unittest.TestCase):
    def test_plain_words_stay_bare(self):
        for s in ("xc7z020clg400-1", "/a/b/c.dcp", "ExtraNetDelay_high", "100%", "a=b"):
            self.assertEqual(quote(s), s)

    def test_spaces_are_braced(self):
        self.assertEqual(quote("/a b/c"), "{/a b/c}")

    def test_bool(self):
        self.assertEqual(quote(True), "true")

    def test_empty_list(self):
        self.assertEqual(tcl_list([]), "[list]")

    @unittest.skipUnless(TCLSH, "tclsh not installed")
    def test_round_trip_through_real_tcl(self):
        # Each value is set, then printed as hex so nothing is lost in transit.
        lines = []
        for i, s in enumerate(NASTY):
            lines.append(f"set v{i} {quote(s)}")
            lines.append(f"binary scan [encoding convertto utf-8 $v{i}] H* h; puts $h")
        lines.append(f"set l {tcl_list(NASTY)}")
        lines.append("puts [llength $l]")
        out = subprocess.run([TCLSH], input="\n".join(lines), capture_output=True,
                             text=True, check=True).stdout.split("\n")
        for i, s in enumerate(NASTY):
            self.assertEqual(bytes.fromhex(out[i]).decode("utf-8"), s, f"value {i}: {s!r}")
        self.assertEqual(int(out[len(NASTY)]), len(NASTY))


if __name__ == "__main__":
    unittest.main()
