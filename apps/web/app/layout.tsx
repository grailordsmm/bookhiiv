import "./style.css";
export const metadata = {
  title: "BookHiiv · Convert to eBook",
  description:
    "Format a manuscript or check an existing EPUB. Preview and download your book without signing up.",
};
export default function Layout({ children }: { children: React.ReactNode }) {
  return (
    <html lang="en">
      <body>{children}</body>
    </html>
  );
}
