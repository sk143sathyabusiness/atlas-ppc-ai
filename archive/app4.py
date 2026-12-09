import os
os.environ["KMP_DUPLICATE_LIB_OK"] = "TRUE"
from dotenv import load_dotenv
load_dotenv()
import pandas as pd
import streamlit as st
print("OPENROUTER_API_KEY =", os.getenv("OPENROUTER_API_KEY"))
print("PINECONE_API_KEY =", os.getenv("PINECONE_API_KEY"))

from pinecone import Pinecone, ServerlessSpec
from sentence_transformers import SentenceTransformer


from agno.agent import Agent
from agno.models.openrouter import OpenRouter

# ---- 1. Load Environment Variables from .env ----
#load_dotenv()

# GOOGLE_API_KEY = os.getenv("GOOGLE_API_KEY")
PINECONE_API_KEY = os.environ["PINECONE_API_KEY"]
OPENROUTER_API_KEY = os.environ["OPENROUTER_API_KEY"]
INDEX_NAME = "csv-index"
DIM = 384  # MiniLM-L6-v2 output size

embedder = SentenceTransformer("sentence-transformers/all-MiniLM-L6-v2")
pc = Pinecone(api_key=PINECONE_API_KEY)

if INDEX_NAME not in [i.name for i in pc.list_indexes()]:
    pc.create_index(
        name=INDEX_NAME,
        dimension=DIM,
        metric="cosine",
        spec=ServerlessSpec(cloud="aws", region="us-east-1"),
    )
index = pc.Index(INDEX_NAME)

_state = {"df": None}


# ---- Tool 1: describe_data ----
def describe_data(csv_path: str) -> str:
    """Load a CSV file and return a summary of its structure (columns, dtypes, row count, sample rows)."""
    df = pd.read_csv(csv_path)
    _state["df"] = df

    return (
        f"Rows: {len(df)}\n"
        f"Columns: {list(df.columns)}\n"
        f"Dtypes:\n{df.dtypes.to_string()}\n"
        f"Sample:\n{df.head(3).to_string()}"
    )


# ---- Tool 2: embed_and_store (simplified) ----
def embed_and_store(csv_path: str = None) -> str:
    """Embed all rows of a CSV (all columns concatenated as text) and upsert into Pinecone."""
    print("Embed and store called")
    df = _state["df"] if _state["df"] is not None else pd.read_csv("data.csv")

    texts = df.astype(str).agg(" | ".join, axis=1).tolist() # chunking
    embeddings = embedder.encode(texts).tolist() # embedding
    print("Embeddings generated")
    vectors = [
        {"id": str(i), "values": emb, "metadata": {"text": text}}
        for i, (emb, text) in enumerate(zip(embeddings, texts))
    ]

    index.upsert(vectors=vectors) # db insertion
    print("Embeddings stored successfully to pinecone")
    return f"Embedded and stored {len(vectors)} rows into Pinecone index '{INDEX_NAME}'."


# ---- Tool 3: search_similar ----
def search_similar(query: str) -> str:
    """Search Pinecone for rows most similar to the query text."""
    print("Search similar tool")
    emb = embedder.encode(query).tolist()
    results = index.query(vector=emb, top_k=5, include_metadata=True)
    print("Results", results)
    if not results.matches:
        return "No results found."

    return "\n".join(
        f"[score={m.score:.3f}] {m.metadata.get('text')}" for m in results.matches
    )

# ---- 8. Create the Agent ----
agent = Agent(
    model=OpenRouter(
        id="nvidia/nemotron-3.5-lightning:free",
        api_key=OPENROUTER_API_KEY,
    ),
    tools=[describe_data, embed_and_store, search_similar],
    
    markdown=True,
    instructions=[
        "Use search_similar to answer questions using the stored embeddings.",
    ],
)

#workflow = Workflow(
    #agents=[agent],
    #name="csv_insight_workflow"
#)

# Streamlit UI integration

st.title("ATLAS PPC-AI Agent")

# Upload a CSV file
# uploaded_file = st.file_uploader("Upload a CSV file", type=["csv"])

# if uploaded_file is not None:
#     try:
#         # Define a valid file path where the app has write access
#         file_path = os.path.join(os.getcwd(), "uploaded_data.csv")

#         # Save the uploaded file locally
#         with open(file_path, "wb") as f:
#             f.write(uploaded_file.getbuffer())

#         st.success("File uploaded successfully!")

#         # Run the agent to describe the data
#         response = agent.run("upload the data.csv file data to the vector db using embed_and_store method")
#         # response = agent.run("list female employees born before 1970")
#         st.write("Dataset Summary:")
#         st.text(response)  # Display the summary

#         # Allow the user to download the summary as a CSV file
#         # Convert the summary to a pandas DataFrame
#         summary_df = pd.read_csv(file_path).describe()

#         # Create a CSV file for download
#         csv_data = summary_df.to_csv(index=True)

#         st.download_button(
#             label="Download Dataset Summary as CSV",
#             data=csv_data,
#             file_name="data_summary.csv",
#             mime="text/csv"
#         )
        
#     except Exception as e:
#         # Handle errors gracefully and display an error message
#         st.error(f"Error during file upload: {e}")

# embed_and_store("data.csv")
st.subheader("Ask a question about your data")

user_query = st.text_input("Enter your query:", placeholder="Show Order 10904 status")

if st.button("Run Query"):
    if user_query.strip() == "":
        st.warning("Please enter a query before running.")
    else:
        with st.spinner("Running agent..."):
            try:
                query_response = agent.run(user_query)
                st.subheader("Agent Output")
                st.markdown(query_response.content)
            except Exception as e:
                st.error(f"Error while running query: {e}")
                
                
# Workflow : 
# Upload file -> Chunk -> Embed Docs -> Store in pincone
# Reterival -> User -> Query -> Tool -> Search_similarity -> Results -> Agent -> Summarise