import React, { useRef, useState } from "react";
import * as DocumentPicker from "expo-document-picker";
import * as ImagePicker from "expo-image-picker";
import { Button, Label, State, errorText } from "./ui";
import { validateFile } from "../lib/core";
import { uploadWithProgress } from "../lib/session";
export const documentKinds = ["commercial_invoice", "packing_list", "certificate_of_origin", "bill_of_lading", "certificate_of_analysis", "phytosanitary", "insurance"] as const;
export function Upload({ shipmentId, onComplete }: { shipmentId?: string; onComplete: () => void }) {
  const [kind, setKind] = useState<string>(documentKinds[0]); const [progress, setProgress] = useState<number | null>(null);
  const [error, setError] = useState(""); const [notice, setNotice] = useState(""); const lock = useRef(false);
  async function pick(image: boolean) {
    if (lock.current) return;
    lock.current = true; setError(""); setNotice("");
    try {
      let file: { uri: string; name: string; mimeType?: string; size?: number } | undefined;
      if (image) {
        // The system image picker grants access to the selected image only.
        const result = await ImagePicker.launchImageLibraryAsync({ mediaTypes: ["images"], quality: 1 });
        const a = result.canceled ? undefined : result.assets[0];
        if (a) file = { uri: a.uri, name: a.fileName || "document.jpg", mimeType: a.mimeType || "image/jpeg", size: a.fileSize };
      } else {
        const result = await DocumentPicker.getDocumentAsync({ copyToCacheDirectory: false, type: "*/*" });
        if (!result.canceled) file = result.assets[0];
      }
      if (!file) return;
      const invalid = validateFile(file.name, file.size); if (invalid) throw new Error(invalid);
      const body = new FormData();
      body.append("file", { uri: file.uri, name: file.name, type: file.mimeType || "application/octet-stream" } as unknown as Blob);
      if (shipmentId) { body.append("kind", kind); body.append("shared", "false"); }
      setProgress(0);
      const path = shipmentId ? "/api/v1/trade-operations/shipments/" + shipmentId + "/documents" : "/api/ask/documents";
      await uploadWithProgress(path, body, setProgress);
      setNotice("Upload accepted. Refresh to see processing status."); onComplete();
    } catch (e) { setError(errorText(e)); } finally { lock.current = false; setProgress(null); }
  }
  return <>{shipmentId && <><Label>Document type · {kind.replace(/_/g, " ")}</Label>
    {documentKinds.map(k => <Button key={k} secondary={kind !== k} label={k.replace(/_/g, " ")} onPress={() => setKind(k)} />)}</>}
    <Button secondary label="Choose document" disabled={progress !== null} onPress={() => void pick(false)} />
    {shipmentId && <Button secondary label="Choose image" disabled={progress !== null} onPress={() => void pick(true)} />}
    {progress !== null && <Label>Uploading · {progress}%</Label>}{notice ? <Label>{notice}</Label> : null}<State error={error} /></>;
}
