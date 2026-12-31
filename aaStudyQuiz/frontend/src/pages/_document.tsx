import { Html, Head, Main, NextScript } from "next/document";

import { colors, fonts } from "@/lib/theme";

export default function Document() {
  return (
    <Html lang="en">
      <Head>
        <link rel="preconnect" href="https://fonts.googleapis.com" />
        <link rel="preconnect" href="https://fonts.gstatic.com" crossOrigin="anonymous" />
        <link
          href="https://fonts.googleapis.com/css2?family=Space+Grotesk:wght@400;500;600;700&display=swap"
          rel="stylesheet"
        />
        {/* dangerouslySetInnerHTML, not a JSX text child - React HTML-escapes
            text children (turning the quotes in font-family values into
            &#x27;), and <style> is a raw-text element that never decodes
            those entities back, silently breaking the whole declaration. */}
        <style
          dangerouslySetInnerHTML={{
            __html: `
              *, *::before, *::after { box-sizing: border-box; }
              body { background: ${colors.bg}; color: ${colors.text}; font-family: ${fonts.body}; margin: 0; }
            `,
          }}
        />
      </Head>
      <body>
        <Main />
        <NextScript />
      </body>
    </Html>
  );
}
