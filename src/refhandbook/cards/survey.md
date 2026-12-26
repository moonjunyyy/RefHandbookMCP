# What has been published on a question
WHEN: the state of the literature on a question is wanted, not one paper
KEYS: literature review; related papers; recent papers; state of the art; survey; prior work; 문헌 조사; 최근 논문; 논문들을 정리; 선행 연구; 연구 동향; 논문 찾아
GOAL: what is agreed, what is disputed and what was not found, each from papers that were opened
TAGS: skill papers
SOURCE: PRISMA 2020 and literature-review (K-Dense, MIT), reworded.

1. Write the question, and what makes a paper count or not, before searching.
2. Make three or four queries that share few words: the field's term, its older term, a neighbor field's, the method's.
3. run(name='paper-find', inputs={'query': '<words>', 'since': '2024'}) for each: arXiv and OpenAlex together, doubles merged, with year, venue, citations and identifier. Keep each query with its date and count.
4. From the best three go both ways: what they cite, who cites them. Stop when a round brings nothing that counts.
5. Open each that counts: what it shows, on what, how large, what it does not show. One line a paper in a table. Known by its abstract only: say so.
6. Write it by what is agreed, what is disputed and why, and what was not found, with the queries.
7. IF references will be handed over: each is checked >> sys-citations
