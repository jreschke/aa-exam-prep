import { it, expect } from "vitest";
import { zipSync, strToU8 } from "fflate";
import { matchGuide, wordText } from "@/lib/wordGuide";
it("locates text across Word runs and ignores unrelated content", async () => {
  const phrase = "Sample evidence ".repeat(8);
  const xml = '<w:document xmlns:w="urn:test"><w:p><w:r><w:t>Start </w:t></w:r><w:r><w:t>'+phrase+'</w:t></w:r></w:p></w:document>';
  const data = zipSync({"word/document.xml":new Uint8Array(strToU8(xml)),"other.xml":new Uint8Array(strToU8("extra"))});
  expect(wordText(data.buffer as ArrayBuffer)).toContain("Sample evidence");
  const guide = {name:"Guide.docx",size:data.length,arrayBuffer:async()=>data.buffer} as File;
  const result = await matchGuide([guide],"Guide",["sampleevidence".repeat(5).slice(0,60)]);
  expect(result.text.slice(result.start,result.end)).toMatch(/^Sample evidence/);
  expect(result.text).not.toContain("extra");
  await expect(matchGuide([guide],"Guide",["x".repeat(60)])).rejects.toThrow(/match/);
});
