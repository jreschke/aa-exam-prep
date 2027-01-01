import { LocalPresentations } from "@/components/LocalPresentations";
import type { AppProps } from "next/app";

export default function App({ Component, pageProps }: AppProps) {
  return <LocalPresentations><Component {...pageProps} /></LocalPresentations>;
}
