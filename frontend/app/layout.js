import './globals.css';

export const metadata = {
  title: 'ClipForge',
  description: 'ClipForge frontend container',
};

export default function RootLayout({ children }) {
  return (
    <html lang="en">
      <body>{children}</body>
    </html>
  );
}