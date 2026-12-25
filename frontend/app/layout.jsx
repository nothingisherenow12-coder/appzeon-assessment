import "../src/styles.css";

export const metadata = {
  title: "Orbit | Team Projects",
  description: "Team and project management workspace",
};

export default function RootLayout({ children }) {
  return (
    <html lang="en">
      <body>{children}</body>
    </html>
  );
}
