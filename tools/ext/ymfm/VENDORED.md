# ymfm (vendored subset: YM2151 / OPM only)

- Upstream: https://github.com/aaronsgiles/ymfm (Aaron Giles)
- Commit: 81aec25ccbb98f4873a255f7551ac4dadac59b4a
- Files taken: LICENSE, src/ymfm.h, src/ymfm_fm.h, src/ymfm_fm.ipp, src/ymfm_opm.h, src/ymfm_opm.cpp
  (ymfm_opm.cpp includes ymfm_opm.h and ymfm_fm.ipp; ymfm_opm.h includes ymfm.h and ymfm_fm.h;
  the rest include only the C++ standard library).
- All files are unchanged copies of upstream.
- Licence: BSD-3-Clause (LICENSE, unchanged). Used by tools/sound/ymrender (a build-time tool).
- Update: copy the same files from a newer commit and change the commit line above.
