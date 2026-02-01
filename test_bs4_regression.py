from bs4 import BeautifulSoup

html = '<span class="synonyms">test</span>'
soup = BeautifulSoup(html, 'html.parser')
tag = soup.find('span')

def check_class(x):
    # print(f"Checking {x}")
    return x and "onyms" in x

found = soup.find_all("span", class_=check_class)
print(f"Found: {found}")
