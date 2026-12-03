"use strict";

// HWPX는 XML 파트를 담는 ZIP 문서다. 작은 보고서이므로 각 파트는 압축 없이 저장한다.
function zipHwpxFiles(files) {
  const utf8 = new TextEncoder();
  const localParts = [];
  const directoryParts = [];
  let offset = 0;
  let directorySize = 0;
  const dosDate = 0x21; // 1980-01-01, ZIP에서 표현 가능한 첫 날짜
  const utf8Flag = 0x0800;

  for (const [path, value] of files) {
    const name = utf8.encode(path);
    const contents = utf8.encode(value);
    const crc = zipChecksum(contents);

    const local = new DataView(new ArrayBuffer(30));
    local.setUint32(0, 0x04034b50, true);
    local.setUint16(4, 20, true);
    local.setUint16(6, utf8Flag, true);
    local.setUint16(12, dosDate, true);
    local.setUint32(14, crc, true);
    local.setUint32(18, contents.length, true);
    local.setUint32(22, contents.length, true);
    local.setUint16(26, name.length, true);

    const central = new DataView(new ArrayBuffer(46));
    central.setUint32(0, 0x02014b50, true);
    central.setUint16(4, 20, true);
    central.setUint16(6, 20, true);
    central.setUint16(8, utf8Flag, true);
    central.setUint16(14, dosDate, true);
    central.setUint32(16, crc, true);
    central.setUint32(20, contents.length, true);
    central.setUint32(24, contents.length, true);
    central.setUint16(28, name.length, true);
    central.setUint32(42, offset, true);

    localParts.push(local.buffer, name, contents);
    directoryParts.push(central.buffer, name);
    offset += local.byteLength + name.length + contents.length;
    directorySize += central.byteLength + name.length;
  }

  const end = new DataView(new ArrayBuffer(22));
  end.setUint32(0, 0x06054b50, true);
  end.setUint16(8, files.length, true);
  end.setUint16(10, files.length, true);
  end.setUint32(12, directorySize, true);
  end.setUint32(16, offset, true);
  return new Blob([...localParts, ...directoryParts, end.buffer], { type: "application/hwp+zip" });
}

function zipChecksum(bytes) {
  let crc = 0xffffffff;
  for (const byte of bytes) {
    crc ^= byte;
    for (let shift = 0; shift < 8; shift++) {
      crc = (crc >>> 1) ^ ((crc & 1) ? 0xedb88320 : 0);
    }
  }
  return (crc ^ 0xffffffff) >>> 0;
}

function hwpxXmlText(value) {
  return value.replace(/[^\u0009\u000a\u000d\u0020-\ud7ff\ue000-\ufffd\u{10000}-\u{10ffff}]/gu, "")
    .replace(/[&<>"']/g, char => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&apos;" }[char]));
}

function buildBriefingHwpx(template, briefing) {
  if (template?.files?.mimetype !== "application/hwp+zip" || !template.sectionStart ||
      !template.firstRun || !Number.isInteger(template.keepNext)) {
    throw new Error("HWPX template unavailable");
  }

  const paragraphs = [
    [7, briefing.title, true],
    [8, briefing.subtitle, true],
    [0, "", true],
  ];
  for (const group of briefing.groups) {
    paragraphs.push([9, `[${group.name}]`, true]);
    for (const item of group.items) {
      paragraphs.push([9, item.title, Boolean(item.summary)]);
      if (item.summary) paragraphs.push([0, item.summary, false]);
      paragraphs.push([0, "", false]);
    }
  }

  const body = paragraphs.map(([shape, text, keepNext], index) => {
    const properties = keepNext ? template.keepNext : 0;
    return `<hp:p id="${index + 1}" paraPrIDRef="${properties}" styleIDRef="0" pageBreak="0" columnBreak="0" merged="0">` +
      (index === 0 ? template.firstRun : "") +
      `<hp:run charPrIDRef="${shape}"><hp:t>${hwpxXmlText(text)}</hp:t></hp:run></hp:p>`;
  }).join("");

  const files = [["mimetype", template.files.mimetype],
    ...Object.entries(template.files).filter(([name]) => name !== "mimetype"),
    ["Contents/section0.xml", template.sectionStart + body + "</hs:sec>"],
    ["Preview/PrvText.txt", paragraphs.map(([, text]) => text).join("\r\n")],
  ];
  return zipHwpxFiles(files);
}
