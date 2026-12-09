import gradio as gr
import os
import requests
from bs4 import BeautifulSoup
import cohere
from dotenv import load_dotenv

# Load environment variables
load_dotenv()

COHERE_API_KEY = os.environ["COHERE_API_KEY"]

llm = cohere.ClientV2(COHERE_API_KEY) # llm

HEADERS = {
    "User-Agent": (
        "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 "
        "(KHTML, like Gecko) Chrome/91.0.4472.124 Safari/537.36"
    )
}

# Data reterival
def web_search_duckduckgo(query, max_results=5):
    """Search DuckDuckGo and fetch a short snippet of text from each result page."""
    DUCKDUCKGO_SEARCH_URL = "https://html.duckduckgo.com/html/"

    resp = requests.post(
        DUCKDUCKGO_SEARCH_URL, data={"q": query}, headers=HEADERS, timeout=10
    ) # API Call
    resp.raise_for_status()
    soup = BeautifulSoup(resp.text, "html.parser")
    links = soup.find_all("a", class_="result__a", limit=max_results)

    web_docs = []
    for link in links:
        href = link.get("href")
        if not href:
            continue

        title = link.get_text(strip=True)  # fallback title from the search result itself

        try:
            page = requests.get(href, headers=HEADERS, timeout=10) # one by one reading the cotents of the page
            page.raise_for_status()
            page_soup = BeautifulSoup(page.text, "html.parser")

            # Use the real page <title> if we can get one
            if page_soup.title and page_soup.title.string:
                title = page_soup.title.string.strip()

            # Strip script/style tags so get_text() isn't full of JS/CSS junk
            for tag in page_soup(["script", "style"]):
                tag.decompose()

            text = page_soup.get_text(separator=" ", strip=True)
            snippet = text[:1500]  # keep documents small, plenty for the model to work with

        except requests.RequestException:
            # If a page fails to load, skip its content but keep the title/link info
            snippet = ""

        web_docs.append({
            "data": {
                "title": title,
                "url": href,
                "snippet": snippet,
            }
        })
    print("WEB DOCUMENTS", web_docs)
    return web_docs


def agentic_rag_with_cohere(query, web_docs):
    """Send the query + retrieved documents to Cohere for a grounded answer."""
    if not web_docs:
        return "No search results were found, so I couldn't ground an answer in current data."

    response = llm.chat(
        model="command-a-plus-05-2026",
        messages=[{
            "role": "user",
            "content": query
        }],
        documents=web_docs,  # already in the {"data": {...}} shape Cohere expects
    )

    # response.message.content is a list of content blocks; join any text blocks
    text_parts = [
        block.text for block in response.message.content
        if getattr(block, "type", None) == "text"
    ]
    return "\n".join(text_parts) if text_parts else "The model returned no text content."


def market_research_agent(query):
    if not query or not query.strip():
        return "Please enter a query."
    try:
        web_docs = web_search_duckduckgo(query)
        return agentic_rag_with_cohere(query, web_docs)
    except Exception as e:
        return f"Something went wrong while researching this query: {e}"


iface = gr.Interface(
    fn=market_research_agent,
    inputs=gr.Textbox(label="Enter Your Market Research Query"),
    outputs=gr.Markdown(label="Agent Response"),
    title="Market Research Agent",
    description="This agent uses real-time web search and Cohere's LLM for adaptive market research.",
)

if __name__ == "__main__":
    iface.launch()