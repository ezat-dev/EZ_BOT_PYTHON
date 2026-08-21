import chromadb
import langchain_core

print(f"chromadb       : {chromadb.__version__}")
print(f"langchain-core : {langchain_core.__version__}")

# langchain-chroma 버전은 pip으로 확인
import subprocess
result = subprocess.run(
    ["pip", "show", "langchain-chroma"],
    capture_output=True, text=True
)
for line in result.stdout.splitlines():
    if line.startswith("Version"):
        print(f"langchain-chroma: {line.split(': ')[1]}")

# 유사도 점수 테스트
client = chromadb.PersistentClient(path="./chroma_db_test")
col = client.get_or_create_collection("test")
col.add(documents=["테스트 문서입니다"], ids=["test1"])

result = col.query(query_texts=["테스트"], n_results=1, include=["distances"])
distance = result["distances"][0][0]
score = 1 - distance

print(f"\n거리값: {distance}")
print(f"유사도: {score:.4f}")
print("✅ 정상" if score > 0 else "❌ 여전히 0 — 버전 문제 지속")