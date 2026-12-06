# Third-party notices

No project-wide license has been selected. References to third-party work do
not grant a license to this kit or to original-game content.

## External projects

These tools and references are installed or consulted separately, not bundled:

- [XORcyst](https://github.com/khansen/xorcyst): assembler and linker.
- [FCEUX](https://github.com/TASEmulators/fceux) and
  [SameBoy](https://github.com/LIJI32/SameBoy): emulators used by the tests.
- [NESrev](https://github.com/khansen/nesrev): assembly conventions and reverse-engineering articles.
- [Pan Docs](https://gbdev.io/pandocs/) and
  [NESdev](https://www.nesdev.org/wiki/Nesdev_Wiki): hardware documentation.

Consult their own license terms when obtaining or redistributing them.
Game-specific research credits and notices are in the corresponding
[game README](README.md#games). The [bezel template](docs/BEZEL.md) is authored
for this project.

## Bundled modifications

`core/fceux/*.patch` modify the source of FCEUX, which is licensed under the GNU
General Public License, version 2. The changed Qt files also allow any later
version. The patches are offered under the same terms as the files they modify.
The license text is in [`core/fceux/COPYING`](core/fceux/COPYING).

`core/tools/build_fceux.py` applies the patches to an upstream checkout. Apart
from the few lines of context in the patches, this kit contains no FCEUX source
and no binaries.

## Affiliation

This project is unofficial and is not affiliated with or endorsed by Nintendo.
Game Boy, NES and other referenced marks belong to their respective owners.
References identify compatibility and do not imply endorsement.
