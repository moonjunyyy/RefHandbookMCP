"""0.28.0: a post an administrator blocked, put right and answered by the one whose it is; and one let through again."""

AT = "/blog/api/v1/posts"


def day(bed):
    mina, sora = bed.person("mina").sign_in(), bed.person("sora").sign_in()
    held, through = (post(sora, title) for title in ("안 쓰는 물건 나눕니다", "책장 정리한 날"))
    mina.put(f"{AT}/{held}/block", {"kind": "rights", "why": "3번째 줄에 다른 사람의 전화번호가 있습니다", "days": 14})
    sora.put(f"{AT}/{held}", {"body": "쪽지로 연락 주세요\n", "version": sora.get(f"{AT}/{held}")["version"]})
    sora.post(f"{AT}/{held}/publish")
    sora.post(f"{AT}/{held}/answer", {"text": "번호를 지웠습니다"})
    mina.put(f"{AT}/{through}/block", {"kind": "rights", "why": "사진에 얼굴이 나옵니다"})
    mina.ask("DELETE", f"{AT}/{through}/block")


def post(sora, title):
    pid = sora.post(AT, {"title": title})["id"]
    sora.put(f"{AT}/{pid}", {"body": "연락은 전화로\n", "version": sora.get(f"{AT}/{pid}")["version"]})
    sora.post(f"{AT}/{pid}/publish")
    return pid
