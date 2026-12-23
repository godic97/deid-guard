"""Find personal data in running text: names, addresses, birth dates, IDs.

The detectors in detectors.py match values that look personal by themselves.
A name does not, so everything here needs a cue next to the value: a label
("성명: ", "Patient: ") or a title ("홍길동 님", "Dr. Smith").
"""
from __future__ import annotations

import re
from typing import List, NamedTuple

from .profile import SURNAMES


class Finding(NamedTuple):
    kind: str  # name, address, birthdate or identifier
    start: int
    end: int
    value: str


# Words that start with a surname syllable and sit where a name would.
NOT_NAMES = set(
    "위해서 원상태 봉우리 성명권 진단 진단명 성별 전화 전화번호 소속 직위 직책 주민번호 방법 위치 금액 신장 오전 오후 정상 이력 고객 고객사 고객명 구성원 구매자 기록자 기관명 기획자 남성 여성 노인 담당 담당자 대상 대상자 문의 문의자 방문 방문자 "
    "배우자 백엔드 변경 변수 변수명 보호자 본인 부모 부서 부서장 사람 사용 사용자 사원 서버 서비스 선생 선택 설계자 설명 "
    "성명 성인 성함 소유자 손님 송신자 수신 수신자 신규 신청 신청인 신청자 심사자 안내 양식 어머니 연구 연구원 연구자 "
    "연락 연락처 우리 운영 운영자 원무과 위원 유저 유족 유형 은행 이동 이름 이메일 이번 이사 이상 이용 이용자 이전 이후 "
    "인턴 임직원 임상 임시 작성 전공 전공의 전담 전문 전문의 전원 전임의 전체 정규직 정보 제목 조교 조회 주민 주소 주임 "
    "주치의 주문자 지도 지원 지원자 지정 직원 진료 진행 차기 참석 참석자 채용 최고 최종 추가 표시 피보험자 필수 하나 "
    "학생 한국 현재 확인 환자 황제 문자열 미정 없음 이하 전문가 전자 정수 공백 소재지 민주주 위치한 여대생 이미지 정규식 남원양 구성비 변화한 유명한 한정한 진정한 주재한 주도한 소유한 조성한 강조한 제정한 지정한 제안한 이용한 사용한 안정한 전제한 조정한 지지한 인정한 추진한 추천인 선수단 정치인 지우지 민주화 정상화 한자어 공백 기본 기타 생략 여부 임의 구분 주요 "
    "방금 하위 상위 신입 원장 유명 양쪽 모두 모든 어떤 어느 이런 그런 저런 여러 각자 서로 다른 같은 해당 관련".split()
)
# Syllables common in the first and second position of two-syllable given names. A bare
# three-syllable word counts as a name only when both fit; "정규화" and "임베딩" do not.
_GIVEN1 = set("가강건경관광규근금기길나남다단대도동두라란래려령리마명무문미민범병보복봄빈사상새서석선설세소솔수숙순슬승시신"
              "아안애양언여연영예오옥완용우원유윤율은의이인일자재정제종주준중지진찬창채천철청초충치태필하학한해향헌혁현형혜호홍화"
              "환효훈휘희")
_GIVEN2 = set("강건걸결경곤관교구국권규균근기길나남녀단담덕돈동도두라란람래량령례록률름리린림만명모목무문미민범별봉빈빛산삼상서석선섭성"
              "세솔송수숙순슬승식신아안애양언연열엽영예오옥완용우욱운웅원월유윤율은을음인일임재점정조종주준중진찬창채천철춘"
              "출태택필하학한해향헌혁현형혜호홍화환효훈휘희지")
_SUFFIX_WORD = re.compile(r"나라$|^.(?:관|응|능|특|속|방|두|개|정|동|사)성$")  # 송나라, 연관성
_S = "[" + "".join(sorted(SURNAMES)) + "]"
_COMPOUND = ("남궁", "황보", "제갈", "선우", "독고", "사공", "서문")
_NAME3 = rf"(?:(?:{'|'.join(_COMPOUND)})[가-힣]{{1,2}}|{_S}[가-힣]{{2}})"
_NAME = rf"(?:{_NAME3}|{_S}[가-힣])"
_PARTICLE = r"(?:께서는|께서|에게서|에게|한테|이랑|으로|에서|이며|이고|이다|님|씨|은|는|이|가|을|를|의|과|와|도|만|께|랑|로)"
_AFTER = rf"(?={_PARTICLE}?(?![가-힣A-Za-z0-9]))"
_ROLE = (r"환자|보호자|피보험자|수진자|고객|회원|직원|사원|학생|담당자|담당의|주치의|작성자|신청인|신청자|수신인|발신인|"
         r"진료의|집도의|간병인|배우자|대표자|책임자|연구자|검사자|판독의|간호사|교수|의사|과장|팀장|대리|원장")
_LABEL = rf"(?:성명|성함|이름|(?:{_ROLE})(?:\s?(?:성명|이름|명))?|참석자|참여자|수신|발신|참조|의사명|대표)"
_TITLE = (r"(?:님|씨|군|양|교수|과장|부장|차장|대리|팀장|원장|실장|국장|본부장|센터장|간호사|의사|선생님?|환자|대표|이사|사장|"
          r"변호사|기자|박사|주임|사원|위원|의원|전공의|전문의|약사|기사|보호자)")
_SEP = r"[ \t*_]*[:：|=][ \t*_|]*"

_KO_LABELLED = re.compile(rf"(?<![가-힣]){_LABEL}(?:\([^()\n]{{1,12}}\))?{_SEP}({_NAME}){_AFTER}")
_KO_LIST = re.compile(rf"(?<![가-힣])(?:참석자|참여자|수신|참조|담당자|작성자){_SEP}([^\n]{{2,200}})")
_KO_ROLE = re.compile(rf"(?<![가-힣])(?:{_ROLE})\s({_NAME3}){_AFTER}")
_KO_TITLED = re.compile(rf"(?<![가-힣])({_NAME3})(?:\s?{_TITLE}){_AFTER}")
# "안은우 010-2345-6789", "안은우 <a@b.kr>": contact data right after a name.
_KO_CONTACT = re.compile(rf"(?<![가-힣])({_NAME3})[ \t]*[,(<|:/]?[ \t]*(?=(?:\+82|0\d{{1,2}})[-. ]?\d{{3,4}}[-. ]?\d{{4}}|\d{{6}}-[1-8]|[\w.+-]+@\w)")
_LIST_ITEM = re.compile(rf"(?<![가-힣])({_NAME3})(?=(?:\s?{_TITLE})?\s*(?:\([^()\n]*\)\s*)?(?:[,、·/]|$))")

# No cue but a particle that marks a person or a subject: "홍길동이 방문했다".
_KO_BARE = re.compile(
    rf"(?<![가-힣])({_S}[가-힣]{{2}})(?=(?:께서는|께서|에게서|에게|한테|이랑|이고|이며|이다|입니다|은|는|이|가|과|와|의)(?![가-힣A-Za-z0-9]))")

_CAP = r"[A-Z](?:'[A-Z])?[a-z]+(?:[-'][A-Z]?[a-z]+)?"
_EN_FULL = rf"{_CAP}(?:[ \t]+[A-Z]\.?)?(?:[ \t]+{_CAP}){{1,2}}"
_EN_LABELLED = re.compile(
    r"\b(?:(?:[Ff]ull|[Pp]atient|[Cc]ustomer|[Mm]ember|[Ee]mployee|[Gg]uardian|[Cc]ontact)[ \t]+[Nn]ame|Name|Patient|Physician|"
    rf"Attending|Guardian|Next of kin|Emergency contact|Attendees?){_SEP}({_EN_FULL})\b")
_EN_TITLED = re.compile(rf"\b(?:Mr|Mrs|Ms|Miss|Dr|Prof)\.?[ \t]+({_EN_FULL}|{_CAP})\b")

_SIDO = (r"(?:서울|부산|대구|인천|광주|대전|울산|세종|경기|강원|충북|충남|전북|전남|경북|경남|제주|충청[남북]|전라[남북]|경상[남북])"
         r"(?:특별자치시|특별자치도|특별시|광역시|도|시)?")
_ADDRESS = re.compile(
    rf"(?<![가-힣])(?:{_SIDO}[ \t]+)?[가-힣]{{1,8}}(?:시|군|구)[ \t]+(?:[가-힣0-9]+(?:시|군|구|읍|면|동|리)[ \t]+){{0,4}}"
    r"(?:[가-힣0-9]+(?:로|길)(?:[ \t]*\d+번?길)?[ \t]*\d+(?:-\d+)?|[가-힣0-9]+(?:동|리)[ \t]+\d+(?:-\d+)?(?:번지)?)"
    r"(?:,?[ \t]*(?:[가-힣A-Za-z0-9]+(?:아파트|빌라|오피스텔|타워|빌딩)[ \t]*)?(?:\d+동[ \t]*)?(?:\d+층[ \t]*)?(?:\d+호)?)?")
_EN_ADDRESS = re.compile(
    rf"\b\d{{1,5}}[ \t]+(?:{_CAP}[ \t]+){{1,3}}(?:St|Street|Ave|Avenue|Rd|Road|Blvd|Boulevard|Ln|Lane|Dr|Drive|Ct|Court)\b\.?"
    rf"(?:,[ \t]*(?:Apt|Unit|Suite)\.?[ \t]*\w+)?(?:,[ \t]*{_CAP}(?:[ \t]{_CAP})?)?(?:,[ \t]*[A-Z]{{2}}(?:[ \t]+\d{{5}})?)?")

_BIRTH = re.compile(
    rf"(?:생년월일|생일|출생일?|[Dd]ate of [Bb]irth|DOB|[Bb]irth ?[Dd]ate)(?:{_SEP}|[ \t]+)"
    r"(\d{4}[-./]\d{1,2}[-./]\d{1,2}|\d{4}년[ \t]*\d{1,2}월[ \t]*\d{1,2}일|\d{1,2}/\d{1,2}/\d{4})")
_ID = re.compile(
    r"(?:(?:환자|등록|차트|병록|회원|고객|직원|사원|수험|접수)[ \t]?번호|사번|학번|MRN|(?:[Pp]atient|[Mm]ember|[Ee]mployee|[Cc]ustomer|[Ss]tudent)"
    rf"[ \t]?(?:ID|No\.?|[Nn]umber))(?:{_SEP}|[ \t]+#?)([A-Za-z]{{0,6}}[-_]?\d[A-Za-z0-9-]{{3,}})(?![\w])")


def is_name(value: str) -> bool:
    return value not in NOT_NAMES


def plausible(value: str) -> bool:
    """Whether a Korean word is built like a full name; longer or compound names pass as they are."""
    if not is_name(value) or _SUFFIX_WORD.search(value):
        return False
    return len(value) != 3 or value[:2] in _COMPOUND or (value[1] in _GIVEN1 and value[2] in _GIVEN2)


def find_personal(text: str) -> List[Finding]:
    """Non-overlapping findings in text order."""
    found: List[Finding] = []

    def add(kind: str, start: int, end: int) -> None:
        value = text[start:end].rstrip(" \t,")
        end = start + len(value)
        if value and all(end <= f.start or start >= f.end for f in found):
            found.append(Finding(kind, start, end, value))

    for kind, pattern in (("birthdate", _BIRTH), ("identifier", _ID)):
        for m in pattern.finditer(text):
            add(kind, *m.span(1))
    for pattern in (_ADDRESS, _EN_ADDRESS):
        for m in pattern.finditer(text):
            add("address", *m.span())
    for m in _KO_LIST.finditer(text):
        for item in _LIST_ITEM.finditer(m.group(1)):
            if is_name(item.group(1)):
                add("name", m.start(1) + item.start(1), m.start(1) + item.end(1))
    for m in _KO_LABELLED.finditer(text):
        if is_name(m.group(1)):
            add("name", *m.span(1))
    for pattern in (_KO_ROLE, _KO_TITLED, _KO_CONTACT):
        for m in pattern.finditer(text):
            if plausible(m.group(1)):
                add("name", *m.span(1))
    for m in _KO_BARE.finditer(text):
        name = m.group(1)
        # "정규화는" is far more often a process than a person, and "사용하는" a verb; "정윤하는" loses to that.
        # "민주주의" ends like "민주주 + 의".
        if plausible(name) and name[2] != "화" and text[m.end() - 1:m.end() + 1] != "주의" and not (name[2] == "하" and text[m.end():m.end() + 1] in "는고며"):
            add("name", *m.span(1))
    for pattern in (_EN_LABELLED, _EN_TITLED):
        for m in pattern.finditer(text):
            add("name", *m.span(1))
    found.sort(key=lambda f: f.start)
    return found
