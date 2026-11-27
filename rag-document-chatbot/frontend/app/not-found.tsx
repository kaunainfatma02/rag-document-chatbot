import Link from "next/link";

export default function NotFound() {
  return (
    <div className="flex min-h-[60vh] flex-col items-center justify-center px-6 text-center">
      <p className="text-sm font-medium text-accent-text">404</p>
      <h1 className="mt-2 text-xl font-semibold text-ink">Page not found</h1>
      <Link href="/" className="mt-4 text-sm text-muted underline hover:text-ink">Back to dashboard</Link>
    </div>
  );
}
