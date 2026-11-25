"use client";
import { Button } from "@/components/ui/button";
import { Card, CardContent, CardHeader, CardTitle } from "@/components/ui/card";

export default function Error({ reset }: { error: Error; reset: () => void }) {
  return (
    <main className="mx-auto max-w-[520px] px-4 pt-20">
      <Card>
        <CardHeader><CardTitle className="text-xl">Something went wrong / เกิดข้อผิดพลาด</CardTitle></CardHeader>
        <CardContent><Button variant="outline" onClick={reset}>Retry / ลองใหม่</Button></CardContent>
      </Card>
    </main>
  );
}
