import os
import sys

"""
Replace: <!--index:extopics-->
With:    <LI><A HREF="<context>">Topic Name</A>
         <LI><A HREF="<context2>">Topic Name2</A>
Note: The replacement string must be on one line.
Usage:
      AdExtTopics.py htmlfile ext_overviewfile
"""


def processFile(input, out, extLinksHTML, extTopicHTML, importantHTML):
    while 1:
        line = input.readline()
        if not line:
            break
        line = line.replace("<!--index:exlinks-->", extLinksHTML)
        line = line.replace("<!--index:extopics-->", extTopicHTML)
        line = line.replace("<!--index:eximportant-->", importantHTML)
        out.write(line + "\n")


def genHTML(doc):
    s = ""
    for cat in doc:
        s += f"<H3>{cat.label}</H3>\n"
        dict = {item.name: item.href for item in cat.overviewItems.items}
        for k in sorted(dict):
            s += f'<LI><A HREF="html/{dict[k]}">{k}</A>\n'
    return s


def genLinksHTML(links):
    s = ""
    for link in links:
        s += f'<LI><A HREF="{link.href}">{link.name}</A>\n'
    return s


import document_object


def main():
    if len(sys.argv) != 2:
        print("Invalid args")
        sys.exit(1)
    file = sys.argv[1]
    doc = document_object.GetDocument()
    linksHTML = genLinksHTML(doc.links)
    extTopicHTML = genHTML(doc)
    importantHTML = genLinksHTML(doc.important)
    with open(file, "r", encoding="utf-8") as input:
        with open(file + ".2", "w", encoding="utf-8") as out:
            processFile(input, out, linksHTML, extTopicHTML, importantHTML)
    sCmd = 'del "%s"' % file
    os.unlink(file)
    os.rename(file + ".2", file)


if __name__ == "__main__":
    main()
