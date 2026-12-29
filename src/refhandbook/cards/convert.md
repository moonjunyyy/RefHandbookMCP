# A file in the wrong format
KIND: reference
WHEN: a file has to become another format, or its text, pictures or sound are to be taken out
KEYS: convert; docx to pdf; pdf to text; extract text; export; mp4; heic; image format; hwp; hwpx; 변환; PDF 로 바꿔; 텍스트 추출; 형식 바꾸기; 워드; 한글 파일; 압축 풀기
TAGS: skill running

| from → to | in the container |
|---|---|
| Markdown, HTML, docx, LaTeX, epub, one to another | pandoc in.docx -o out.md --extract-media=media |
| Markdown or docx → PDF | pandoc in.md -o out.pdf --pdf-engine=xelatex -V mainfont="Noto Sans CJK KR" |
| LaTeX → PDF | latexmk -xelatex -interaction=nonstopmode main.tex |
| PDF → text | pdftotext -layout in.pdf out.txt (empty: it is a scan, and needs OCR) |
| PDF → pictures | pdftoppm -r 150 -png in.pdf page |
| PDF: some pages; joined | qpdf in.pdf --pages . 1-3 -- out.pdf; qpdf --empty --pages a.pdf b.pdf -- out.pdf |
| picture → another, smaller | magick in.heic -resize 1600x -quality 85 out.jpg |
| video → smaller; its sound; a cut | ffmpeg -i in.mov -crf 26 out.mp4; -vn out.mp3; -ss 10 -t 5 |
| xlsx → csv | run(name='table-look', …) leaves the first sheet as csv |
| yaml → json | yq -o=json in.yaml |
| hwpx → text | unzip -p in.hwpx 'Contents/section*.xml' > s.xml; sed -e 's/<[^>]*>/ /g' s.xml |
| hwp → its first lines | pip install --target /work/py olefile; the stream PrvText, UTF-16LE |
| zip, 7z, tar | 7z x in.zip |

Afterwards open what came out: the number of pages, one page as a picture, the Hangul, the tables. The original stays.
