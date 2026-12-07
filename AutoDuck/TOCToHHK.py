import sys

"""
TOCToHHK.py

Converts an AutoDuck .IDX file into a HTML Help index file.
"""


def convert(input, out):
    line = input.readline()
    out.write(
        """
<!DOCTYPE HTML PUBLIC "-//IETF//DTD HTML//EN">
<HTML>
<HEAD>
<meta name="GENERATOR" content="Python AutoDuck TOCToHHK.py">
<!-- Sitemap 1.0 -->
</HEAD><BODY>
<UL>
"""
    )
    while line != "":
        # chop line
        line = line[:-1]
        fields = line.split("\t")
        if "." in fields[1]:
            keyword = fields[1].split(".")[-1]
        else:
            keyword = fields[1]
        context = fields[0]
        if " " in context:
            context = context.replace(" ", "_")
        out.write(
            f"""    <LI><OBJECT type="text/sitemap">
        <param name="Keyword" value="{keyword}">
        <param name="Name" value="{fields[1]}">
        <param name="Local" value="{context}.html">
        </OBJECT>
"""
        )
        line = input.readline()
    out.write(
        """
</UL>
</BODY></HTML>
"""
    )


def main():
    with open(sys.argv[1], "r", encoding="utf-8") as input:
        with open(sys.argv[2], "w", encoding="utf-8") as out:
            convert(input, out)


if __name__ == "__main__":
    main()
