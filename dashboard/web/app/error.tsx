"use client";

export default function Error({ reset }: { error: Error; reset: () => void }) {
  return (
    <main className="wrap" style={{ paddingTop: 80, maxWidth: 520 }}>
      <div className="card">
        <h1 style={{ fontSize: "1.3rem" }}>Something went wrong / เกิดข้อผิดพลาด</h1>
        <button className="btn" onClick={reset}>Retry / ลองใหม่</button>
      </div>
    </main>
  );
}
