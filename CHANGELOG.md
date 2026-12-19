# Changelog

## [2.3.0](https://github.com/atdr/capsule-caffeine/compare/v2.2.1...v2.3.0) (2026-12-19)


### Features

* **data:** publish serving size and intensity for each pod ([#86](https://github.com/atdr/capsule-caffeine/issues/86)) ([ce4b129](https://github.com/atdr/capsule-caffeine/commit/ce4b129f8853b89f2253c7807f6a9d71ca5c8962))
* **site:** show when the data was last checked ([#85](https://github.com/atdr/capsule-caffeine/issues/85)) ([16d75f3](https://github.com/atdr/capsule-caffeine/commit/16d75f30ec49db6a4dabe9394521112baa9e6cd5))

## [2.2.1](https://github.com/atdr/capsule-caffeine/compare/v2.2.0...v2.2.1) (2026-12-19)


### Bug Fixes

* **shortcut:** report a missing market, not an outdated Shortcut ([#71](https://github.com/atdr/capsule-caffeine/issues/71)) ([088dae3](https://github.com/atdr/capsule-caffeine/commit/088dae3aaf10742c19283ca6dc04d43fb4d2b129))


### Documentation

* say ranges.json classifies new ranges rather than allowing them ([#84](https://github.com/atdr/capsule-caffeine/issues/84)) ([05a9eed](https://github.com/atdr/capsule-caffeine/commit/05a9eed11a654e27e62bb489ea8b213ea82f7f6c))

## [2.2.0](https://github.com/atdr/capsule-caffeine/compare/v2.1.4...v2.2.0) (2026-11-29)


### Features

* **cli:** fail a scrape when many pods go unlisted at once ([#78](https://github.com/atdr/capsule-caffeine/issues/78)) ([7528fa0](https://github.com/atdr/capsule-caffeine/commit/7528fa0ff2ae1b34116d427f9126bf0e38365832))
* **cli:** report scrape warnings as Markdown and annotations ([#74](https://github.com/atdr/capsule-caffeine/issues/74)) ([39541ab](https://github.com/atdr/capsule-caffeine/commit/39541ab30d97715340a2f80027111d0fd6ca3326))
* **data:** keep pods gone from the listing for 3 months ([#76](https://github.com/atdr/capsule-caffeine/issues/76)) ([56130f4](https://github.com/atdr/capsule-caffeine/commit/56130f418e36ff264025dd234f317a48d4c98739))
* **scraper:** retry a failed product page, then carry it as stale ([#77](https://github.com/atdr/capsule-caffeine/issues/77)) ([a422e0e](https://github.com/atdr/capsule-caffeine/commit/a422e0ed50d2dfa46165701e73425918e312aaef))


### Bug Fixes

* **scraper:** name the page in every scrape error ([#73](https://github.com/atdr/capsule-caffeine/issues/73)) ([8c938a5](https://github.com/atdr/capsule-caffeine/commit/8c938a59031a3492d8f02f672758612cfd00517f)), closes [#48](https://github.com/atdr/capsule-caffeine/issues/48)

## [2.1.4](https://github.com/atdr/capsule-caffeine/compare/v2.1.3...v2.1.4) (2026-11-28)


### Bug Fixes

* **merge:** match pods across markets by id base, then name ([8613a44](https://github.com/atdr/capsule-caffeine/commit/8613a448cbf80e8aafe138f3f33310745205bc7e))
* **merge:** prefer a specific caffeine figure over a band midpoint ([5005212](https://github.com/atdr/capsule-caffeine/commit/5005212e01e7d2146db8448c1710bc4beed0f347))
* **scraper:** strip the box suffix from pod names ([8613a44](https://github.com/atdr/capsule-caffeine/commit/8613a448cbf80e8aafe138f3f33310745205bc7e))
* **validate:** check missing caffeine figures per line ([5005212](https://github.com/atdr/capsule-caffeine/commit/5005212e01e7d2146db8448c1710bc4beed0f347))

## [2.1.3](https://github.com/atdr/capsule-caffeine/compare/v2.1.2...v2.1.3) (2026-11-28)


### Bug Fixes

* **data:** map the two sg festive slugs to Limited Edition ([#61](https://github.com/atdr/capsule-caffeine/issues/61)) ([8933852](https://github.com/atdr/capsule-caffeine/commit/8933852b83e210f4d48725916329806457ca458b)), closes [#42](https://github.com/atdr/capsule-caffeine/issues/42)
* **scraper:** anchor caffeine patterns and read the "4g/40ml" typo ([#63](https://github.com/atdr/capsule-caffeine/issues/63)) ([5accf25](https://github.com/atdr/capsule-caffeine/commit/5accf25f13e183e227506ab5539efc395e3fa7ae))
* **validate:** enforce schema date-time and uri formats ([#62](https://github.com/atdr/capsule-caffeine/issues/62)) ([cc0d051](https://github.com/atdr/capsule-caffeine/commit/cc0d0510f1bf94b55cbfd82b31110b32bb0aacf5))

## [2.1.2](https://github.com/atdr/capsule-caffeine/compare/v2.1.1...v2.1.2) (2026-11-13)


### Bug Fixes

* **deps:** Bump soupsieve from 3.0.4 to 4.0 ([#36](https://github.com/atdr/capsule-caffeine/issues/36)) ([30cbff4](https://github.com/atdr/capsule-caffeine/commit/30cbff4f96aa6e01157136c92901e4dd2fd0beee))

## [2.1.1](https://github.com/atdr/capsule-caffeine/compare/v2.1.0...v2.1.1) (2026-10-27)


### Documentation

* add a README banner and the social preview sources ([#19](https://github.com/atdr/capsule-caffeine/issues/19)) ([cabad83](https://github.com/atdr/capsule-caffeine/commit/cabad834222e384282c559eec146028154b40f49))

## [2.1.0](https://github.com/atdr/capsule-caffeine/compare/v2.0.1...v2.1.0) (2026-10-25)


### Features

* **shortcut:** generate the Nespresso Log Shortcut from code ([#16](https://github.com/atdr/capsule-caffeine/issues/16)) ([b54183f](https://github.com/atdr/capsule-caffeine/commit/b54183f2cdd821ab9a60d4fcc22193faf1e78773))

## [2.0.1](https://github.com/atdr/capsule-caffeine/compare/v2.0.0...v2.0.1) (2026-10-24)


### Bug Fixes

* **data:** drop promotions that only repeat other ranges ([#13](https://github.com/atdr/capsule-caffeine/issues/13)) ([9206679](https://github.com/atdr/capsule-caffeine/commit/92066794df90499a99e3bd966b147a5f37b7d3b6))


### Documentation

* link the v2 Shortcut and mark the v1 ones as legacy ([#15](https://github.com/atdr/capsule-caffeine/issues/15)) ([f848d29](https://github.com/atdr/capsule-caffeine/commit/f848d293d0c93959f2162f6a8c219641b5c9db5e))

## [2.0.0](https://github.com/atdr/capsule-caffeine/compare/v1.1.0...v2.0.0) (2026-10-24)


### ⚠ BREAKING CHANGES

* **scraper:** the output is schema 2 (lines > ranges > pods, one file per market) instead of the v1 ranges > pods file.

### Features

* **scraper:** schema v2 with Vertuo, Pro and per-market files ([#7](https://github.com/atdr/capsule-caffeine/issues/7)) ([e93f14b](https://github.com/atdr/capsule-caffeine/commit/e93f14b966487c0e2c10ab24aa23b47afb78c93e))
* **site:** build a static site from capsules.json ([#8](https://github.com/atdr/capsule-caffeine/issues/8)) ([c474ea1](https://github.com/atdr/capsule-caffeine/commit/c474ea1904463c5779ff5b9665b1147b6354e8ba))
