"""0.27.0: volumes that stand packed, as zips, are read as the others are."""


def day(bed):
    sora = bed.person("sora").sign_in()
    packed(bed, sora)


def packed(bed, sora):
    at = "/photos/api/v1/libraries"
    lib = f"{at}/{next(x['id'] for x in sora.get(at)['libraries'] if x['name'] == '책장')}"
    sora.post(f"{lib}/look-again")
    book = "묶음/탐험/2권.cbz"

    def pages():
        return [x["name"] for x in sora.post(f"{lib}/find", {"folder": book, "order": "name", "n": 9})["photos"]]
    bed.until(pages, "the zips: read", 60)
    fourth = pages()[3]
    assert sora.ask("GET", f"{lib}/page?path=책장/{book}/{fourth}").body[:2] == b"\xff\xd8"  # out of the zip, as it is
    sora.put(f"{lib}/reading", {"folder": book, "page": fourth, "at": 3, "of": 5})
