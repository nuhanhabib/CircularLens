import Link from "next/link";

export default function NotFound() {
  return (
    <main id="main" className="flex flex-1 flex-col items-center justify-center gap-3 px-4">
      <h1 className="text-xl font-semibold">Page not found</h1>
      <Link href="/documents" className="text-sm font-medium text-brand-700 hover:underline">
        Go to your documents
      </Link>
    </main>
  );
}
