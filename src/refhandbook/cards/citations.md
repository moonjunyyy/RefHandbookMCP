# References to check
WHEN: a text cites papers, and whether they exist and say what they are cited for is not known
KEYS: check references; citations; bibliography; references exist; DOI; hallucinated citation; retracted; bibtex; 참고문헌; 인용 확인; 진짜 있는 논문; 출처 확인; 문헌 목록
GOAL: each reference resolved to a real paper that says what the sentence says, or marked
TAGS: skill papers

1. List each reference beside the sentence it holds up.
2. run(name='paper-find', inputs={'ids': '10.1371/journal.pcbi.1005619 2602.12670'}): what each DOI or arXiv number really is (title, first author, year) and whether it was retracted.
3. Compare with how it is cited. Another title or author under that number: it is another paper, or none.
4. One without a number: run it with 'query': '<its title>'. Nothing close: "not found", with the query.
5. Open those that carry weight and find the passage that says it. Write the page. If it says less than the sentence, change the sentence.
6. Where a paper only repeats a claim, go to the one that showed it.
7. What could not be opened is marked, not left as it was.
