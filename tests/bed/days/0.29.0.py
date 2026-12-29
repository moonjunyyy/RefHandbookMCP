"""0.29.0: folders of a library set many at once, and part of it taken back; a permission group given to one more member and
taken from another."""

ACCOUNT = "/account/api/v1"
PHOTOS = "/photos/api/v1/libraries"


def day(bed):
    sora, mina = bed.person("sora").sign_in(), bed.person("mina").sign_in()
    lib = f"{PHOTOS}/{next(x['id'] for x in sora.get(PHOTOS)['libraries'] if x['name'] == '책장')}"
    was = sora.get(lib)
    # one press for three folders: two left out of the sorting, one taken as new photos
    sora.patch(lib, {"leave": [*was["leave"], "묶음", "만화/고양이"], "inbox": [*was["inbox"], "만화/모험"]})
    # then undone in part: the cat folder and the new photos are as they were, the bundle stays left out
    sora.patch(lib, {"leave": [*was["leave"], "묶음"], "inbox": was["inbox"]})
    # the project's group of who sorts the dates out: one more member has it, and the first has it no more
    at = f"{ACCOUNT}/projects/atlas"
    role = next(r["id"] for r in mina.get(at)["policy"]["groups"] if r["title"] == "일정 맡은이")
    mina.put(f"{at}/members/sora/roles/{role}")
    mina.ask("DELETE", f"{at}/members/jun/roles/{role}")
