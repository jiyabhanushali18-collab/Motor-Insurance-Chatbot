/**
 * Safe Markdown + Legal Subsection Renderer for MotorCare AI.
 * Escapes raw HTML first to prevent XSS, then formats headings, paragraphs,
 * bold/italic text, ordered/unordered lists, and legal subsection markers.
 */
(function (global) {
  "use strict";

  function escapeHtml(text) {
    return text
      .replace(/&/g, "&amp;")
      .replace(/</g, "&lt;")
      .replace(/>/g, "&gt;")
      .replace(/"/g, "&quot;")
      .replace(/'/g, "&#39;");
  }

  function formatInline(escapedText) {
    // Inline code
    let html = escapedText.replace(/`([^`]+)`/g, "<code>$1</code>");
    // Bold (**text**)
    html = html.replace(/\*\*([^*]+)\*\*/g, "<strong>$1</strong>");
    // Italic (*text*)
    html = html.replace(/(^|[^*])\*([^*\n]+)\*/g, "$1<em>$2</em>");
    // Highlight legal references like Section 149(2) or Sections 146 and 147
    html = html.replace(
      /\b(Section\s+\d{1,3}[A-Z]?(?:\(\d+\))?(?:\([a-z]+\))*)/gi,
      '<span class="legal-ref">$1</span>'
    );
    return html;
  }

  function renderMarkdown(markdownText) {
    if (!markdownText || typeof markdownText !== "string") {
      return "";
    }

    const lines = markdownText.replace(/\r\n/g, "\n").split("\n");
    const output = [];
    let listType = null; // "ul" | "ol"
    let paragraphLines = [];

    function flushParagraph() {
      if (paragraphLines.length === 0) return;
      const combined = paragraphLines.join(" ").trim();
      if (combined) {
        const subMatch = combined.match(/^(\(\d+\)|\([a-z]{1,3}\))\s+(.+)$/i);
        if (subMatch) {
          output.push(
            `<div class="subsection-item"><span class="subsection-marker">${escapeHtml(
              subMatch[1]
            )}</span> ${formatInline(escapeHtml(subMatch[2]))}</div>`
          );
        } else {
          output.push(`<p>${formatInline(escapeHtml(combined))}</p>`);
        }
      }
      paragraphLines = [];
    }

    function closeList() {
      if (listType) {
        output.push(`</${listType}>`);
        listType = null;
      }
    }

    for (const rawLine of lines) {
      const line = rawLine.trim();

      if (!line) {
        flushParagraph();
        closeList();
        continue;
      }

      // Headings (# to ####)
      const headingMatch = line.match(/^(#{1,4})\s+(.+)$/);
      if (headingMatch) {
        flushParagraph();
        closeList();
        const level = headingMatch[1].length;
        output.push(
          `<h${level}>${formatInline(escapeHtml(headingMatch[2]))}</h${level}>`
        );
        continue;
      }

      // Unordered bullet list (* item or - item)
      const ulMatch = line.match(/^[-*•]\s+(.+)$/);
      if (ulMatch) {
        flushParagraph();
        if (listType !== "ul") {
          closeList();
          listType = "ul";
          output.push("<ul>");
        }
        output.push(`<li>${formatInline(escapeHtml(ulMatch[1]))}</li>`);
        continue;
      }

      // Ordered list (1. item)
      const olMatch = line.match(/^\d+\.\s+(.+)$/);
      if (olMatch) {
        flushParagraph();
        if (listType !== "ol") {
          closeList();
          listType = "ol";
          output.push("<ol>");
        }
        output.push(`<li>${formatInline(escapeHtml(olMatch[1]))}</li>`);
        continue;
      }

      // Standalone legal subsection line like "(1) ..." or "(a) ..."
      if (/^(\(\d+\)|\([a-z]{1,3}\))\s+/i.test(line)) {
        flushParagraph();
        closeList();
        paragraphLines.push(line);
        flushParagraph();
        continue;
      }

      // Regular text line
      closeList();
      paragraphLines.push(line);
    }

    flushParagraph();
    closeList();

    return output.join("\n");
  }

  global.MotorCareMarkdown = { render: renderMarkdown };
})(window);
