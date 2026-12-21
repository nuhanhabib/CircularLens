export default function AuthLayout({ children }: LayoutProps<"/">) {
  return (
    <main id="main" className="flex flex-1 flex-col items-center justify-center gap-8 px-4 py-12">
      <p className="text-lg font-semibold tracking-tight text-brand-800">CircularLens</p>
      {children}
    </main>
  );
}
