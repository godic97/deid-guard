import time
import unittest

from deidlib.personal import find_personal, plausible


def found(text):
    return [(f.kind, f.value) for f in find_personal(text)]


def names(text):
    return [f.value for f in find_personal(text) if f.kind == "name"]


class NamesTest(unittest.TestCase):
    def test_labelled_names(self):
        for text, want in [
            ("성명: 홍길동", ["홍길동"]), ("작성자 : 한수아", ["한수아"]), ("| 성명 | 윤예준 |", ["윤예준"]),
            ("이름: 허준", ["허준"]), ("환자명(가명): 김서연", ["김서연"]),
            ("Patient: John Smith", ["John Smith"]), ("Name: Mary O'Brien-Jones", ["Mary O'Brien-Jones"]),
        ]:
            with self.subTest(text):
                self.assertEqual(names(text), want)

    def test_names_with_a_role_title_or_contact(self):
        for text, want in [
            ("환자 김서연은 복통을 호소", ["김서연"]), ("간호사 송서아.", ["송서아"]), ("남궁민수 과장이 답변", ["남궁민수"]),
            ("권유준 환자 퇴원", ["권유준"]), ("안은우 010-2345-6789", ["안은우"]), ("황지유 <a@b.kr>", ["황지유"]),
            ("Dr. Emily Carter and Mr. Lee", ["Emily Carter", "Lee"]),
        ]:
            with self.subTest(text):
                self.assertEqual(names(text), want)

    def test_lists_of_names(self):
        self.assertEqual(names("참석자: 최하은, 정시우 팀장, 강지호(개발)"), ["최하은", "정시우", "강지호"])

    def test_bare_names_need_a_person_like_shape_and_a_particle(self):
        self.assertEqual(names("어제 서도현과 신채원이 만났다"), ["서도현", "신채원"])
        self.assertEqual(names("홍길동"), [])

    def test_ordinary_words_are_not_names(self):
        for text in ["정규화는 필요하다", "임베딩이 느리다", "이미지를 사용하는 문서", "주소: 없음", "이름: 문자열", "담당자: 미정",
                     "송나라가 멸망", "연관성이 높다", "노동자가 많다", "고양이가 있다", "추천인은 필수", "성명 / 연락처",
                     "Name: string", "Patient care is important", "반응성이 좋다", "민주주의 국가", "참석자: 담당자, 미정", "환자 정보는 비공개"]:
            with self.subTest(text):
                self.assertEqual(names(text), [])

    def test_verbs_ending_in_ha_are_not_names(self):
        self.assertTrue(plausible("정윤하"))
        for text in ("정윤하는 것", "정윤하고 나서"):
            self.assertNotIn("정윤하", names(text))
        self.assertEqual(names("정윤주의 의견"), [])
        self.assertEqual(names("정윤하가 왔다"), ["정윤하"])


class OtherKindsTest(unittest.TestCase):
    def test_addresses(self):
        for text in ["서울특별시 강남구 테헤란로 12, 101동 202호", "경기도 성남시 분당구 판교역로 235", "부산광역시 해운대구 우동 1408번지",
                     "221 Baker Street, Boston, MA 02110"]:
            with self.subTest(text):
                self.assertEqual(found(f"주소 {text}"), [("address", text)])

    def test_a_city_alone_is_not_an_address(self):
        self.assertEqual(found("서울특별시 강남구에서 회의, 100 Next Steps"), [])

    def test_birth_dates_need_their_label(self):
        self.assertEqual(found("생년월일: 1985-03-12"), [("birthdate", "1985-03-12")])
        self.assertEqual(found("생년월일 1985년 3월 12일"), [("birthdate", "1985년 3월 12일")])
        self.assertEqual(found("DOB: 04/12/1980"), [("birthdate", "04/12/1980")])
        self.assertEqual(found("작성일: 1985-03-12"), [])

    def test_ids_need_their_label(self):
        self.assertEqual(found("환자번호: P-100234"), [("identifier", "P-100234")])
        self.assertEqual(found("MRN 00482913"), [("identifier", "00482913")])
        self.assertEqual(found("issue 00482913"), [])

    def test_findings_do_not_overlap_and_come_in_order(self):
        fs = find_personal("성명: 홍길동 생년월일: 1985-03-12\n주소: 서울특별시 강남구 테헤란로 12")
        self.assertEqual([f.kind for f in fs], ["name", "birthdate", "address"])
        self.assertTrue(all(a.end <= b.start for a, b in zip(fs, fs[1:])))

    def test_long_unbroken_text_stays_fast(self):
        began = time.monotonic()
        for text in ("가" * 10000, "가나 " * 4000, "Aa " * 4000, "가시 " * 4000, "성명 " * 4000, "a@" * 4000):
            find_personal(text)
        self.assertLess(time.monotonic() - began, 3)


if __name__ == "__main__":
    unittest.main()
