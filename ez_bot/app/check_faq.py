import chromadb
from langchain_chroma import Chroma
from langchain_ollama import OllamaEmbeddings

CHROMA_PATH = r"C:\Users\EZ_CHAT\ez_bot_master\ez_bot\chroma_db"

embeddings = OllamaEmbeddings(model="bge-m3")

# ① 저장된 벡터 확인 (chromadb 직접)
client = chromadb.PersistentClient(path=CHROMA_PATH)
col = client.get_collection("faq_collection")
print(f"저장된 FAQ 수: {col.count()}")
print(f"컬렉션 메타데이터: {col.metadata}")

sample = col.get(limit=3, include=["documents", "embeddings"])
for i, emb in enumerate(sample["embeddings"]):
    zero_count = sum(1 for v in emb if v == 0.0)
    print(f"\n문서: {sample['documents'][i]}")
    print(f"  앞 5개: {emb[:5]}")
    print(f"  0인 값: {zero_count} / 전체: {len(emb)}")

# ② chromadb 직접 쿼리
print("\n--- chromadb 직접 쿼리 ---")
query_vec = embeddings.embed_query("승온")
result = col.query(
    query_embeddings=[query_vec],
    n_results=3,
    include=["documents", "distances"]
)
for i in range(len(result["documents"][0])):
    doc      = result["documents"][0][i]
    distance = result["distances"][0][i]
    score    = 1 - distance
    print(f"{i+1}. 문서: {doc} / distance: {distance:.4f} / score: {score:.4f}")

# ③ langchain_chroma 쿼리
print("\n--- langchain_chroma 쿼리 ---")
vectorstore = Chroma(
    collection_name="faq_collection",
    embedding_function=embeddings,
    persist_directory=CHROMA_PATH
)
results = vectorstore.similarity_search_with_score("승온", k=3)
for doc, score in results:
    print(f"문서: {doc.page_content} / score: {score:.4f}")

# check_faq.py 맨 아래 추가
print("\n--- FAQ 없는 질문 테스트 ---")
test_queries = ["야호", "날씨흐림", "점심뭐먹지"]
query_vec_list = [embeddings.embed_query(q) for q in test_queries]

for i, q in enumerate(test_queries):
    result = col.query(
        query_embeddings=[query_vec_list[i]],
        n_results=1,
        include=["documents", "distances"]
    )
    distance = result["distances"][0][0]
    score = 1 - distance
    matched = result["documents"][0][0]
    print(f"질문: {q:10} / 매칭: {matched:15} / score: {score:.4f} / {'FAQ 사용' if score >= 0.3 else 'GENERAL 넘김'}")

print("\n--- 한글 FAQ 질문 테스트 ---")
korean_queries = ["승온", "유조", "예열", "메인파워", "교반"]

print("\n--- 영문 FAQ 질문 테스트 ---")
english_queries = ["MAIN POWER", "TransFormer", "Mesh Belt", "Fan Motor"]

for queries, label in [(korean_queries, "한글"), (english_queries, "영문")]:
    print(f"\n[{label}]")
    for q in queries:
        vec = embeddings.embed_query(q)
        result = col.query(
            query_embeddings=[vec],
            n_results=1,
            include=["documents", "distances"]
        )
        distance = result["distances"][0][0]
        score = 1 - distance
        matched = result["documents"][0][0]
        print(f"질문: {q:15} / 벡터 앞3개: {vec[:3]} / 매칭: {matched:15} / score: {score:.4f} / {'✅ FAQ' if score >= 0.3 else '❌ GENERAL'}")