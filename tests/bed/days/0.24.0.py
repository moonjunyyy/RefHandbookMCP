"""0.24.0: scans and comics are read as books: which folder holds them, where each person is, and how they read."""


def day(bed):
    sora = bed.person("sora").sign_in()
    reads(sora)


def reads(sora):
    at = "/photos/api/v1/libraries"
    lib = next(x["id"] for x in sora.get(at)["libraries"] if x["name"] == "책장")
    sora.patch(f"{at}/{lib}", {"books": ["만화"]})
    sora.put(f"{at}/{lib}/reading", {"folder": "만화/모험/1권", "page": "7.jpg", "at": 6, "of": 12})
    sora.put(f"{at}/{lib}/reading", {"folder": "만화/고양이", "page": "2.jpg", "at": 1, "of": 5})
    sora.put(f"{at}/{lib}/ways", {"folder": "만화/모험", "how": {"lay": "two", "way": "rtl", "fit": "page", "cover": True, "halve": False}})
