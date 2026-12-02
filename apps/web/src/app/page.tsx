"use client";

import { useRouter } from "next/navigation";
import { useEffect } from "react";

import { useAuth } from "@/components/auth";

export default function Home() {
  const { user, loading } = useAuth();
  const router = useRouter();
  useEffect(() => {
    if (!loading) router.replace(user ? "/research" : "/login");
  }, [loading, user, router]);
  return (
    <div className="flex min-h-screen items-center justify-center text-sm text-slate-500" role="status">
      Loading…
    </div>
  );
}
