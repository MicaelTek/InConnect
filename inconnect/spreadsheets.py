"""Hardened multi-format spreadsheet loader (.xlsx, .ods, .csv, .tsv, .txt) for InConnect.

Supports:
- Native Microsoft Excel (.xlsx) and LibreOffice Calc (.ods) with zero extra dependencies.
- Delimited text (.csv, .tsv, .txt) with auto-detected separator and encoding (including UTF-16LE).
- Clickable hyperlink extraction (<hyperlinks>/.rels, =HYPERLINK(...), and <text:a xlink:href>).
- Multi-sheet selection (picks the first tab containing LinkedIn profile URLs).
- Automatic header-row detection (title banners, blank lines, and headerless lists).
"""

from __future__ import annotations

import posixpath
import re
import zipfile
from pathlib import Path
from typing import Any, Callable
from xml.etree import ElementTree as ET
from xml.parsers import expat

import pandas as pd

# TODO(security): Local desktop app extracts plain text strings only (macros/VBA are
# never parsed or executed); external cloud antivirus scanning is intentionally omitted
# to preserve offline local privacy.

SUPPORTED_SPREADSHEET_EXTENSIONS: tuple[str, ...] = (
    ".xlsx",
    ".csv",
    ".ods",
    ".tsv",
    ".txt",
)
MAX_SPREADSHEET_SIZE_BYTES = 10 * 1024 * 1024  # 10 MB
MAX_ZIP_ENTRIES = 500
MAX_UNCOMPRESSED_BYTES = 40 * 1024 * 1024  # 40 MB cumulative decompressed budget

OLE2_XLS_MAGIC = b"\xd0\xcf\x11\xe0\xa1\xb1\x1a\xe1"
ZIP_MAGIC = b"PK\x03\x04"

GENERIC_LINK_LABELS = {
    "linkedin",
    "perfil",
    "profile",
    "link",
    "url",
    "acessar",
    "clique aqui",
    "ver perfil",
    "abrir",
    "rede",
    "contato",
    "site",
}

_CELL_COL_RE = re.compile(r"^([A-Za-z]+)")


class _ZipReadBudget:
    def __init__(self, limit_bytes: int = MAX_UNCOMPRESSED_BYTES) -> None:
        self.limit_bytes = limit_bytes
        self.used = 0


def _local_name(tag: str) -> str:
    return tag.split("}", 1)[-1] if "}" in tag else tag


def _get_attr_local(elem: ET.Element, local_key: str, default: str = "") -> str:
    if local_key in elem.attrib:
        return elem.attrib[local_key]
    suffix = "}" + local_key
    for k, v in elem.attrib.items():
        if k.endswith(suffix):
            return v
    return default


def _validate_zip_member_name(name: str) -> str:
    if not name or "\x00" in name:
        raise ValueError("Entrada ZIP inválida na planilha.")
    if "\\" in name or name.startswith("/") or ":" in name:
        raise ValueError(f"Caminho inválido detectado na planilha compactada: '{name}'.")
    norm = posixpath.normpath(name)
    if norm in {".", ".."} or norm.startswith("../") or "/../" in f"/{norm}/":
        raise ValueError(f"Path traversal bloqueado na planilha compactada: '{name}'.")
    return norm


def _read_zip_member(
    zf: zipfile.ZipFile,
    member_name: str,
    budget: _ZipReadBudget,
) -> bytes:
    _validate_zip_member_name(member_name)
    info = zf.getinfo(member_name)
    if info.file_size > budget.limit_bytes or budget.used + info.file_size > budget.limit_bytes:
        raise ValueError("Planilha excede o limite seguro de descompactação (40 MB).")

    chunks: list[bytes] = []
    with zf.open(info, "r") as stream:
        while True:
            chunk = stream.read(65536)
            if not chunk:
                break
            budget.used += len(chunk)
            if budget.used > budget.limit_bytes:
                raise ValueError("Planilha excede o limite seguro de descompactação (40 MB).")
            chunks.append(chunk)
    return b"".join(chunks)


def _forbid_xml_construct(*_args: Any) -> None:
    raise ValueError(
        "Estrutura XML bloqueada por segurança (DTD ou entidades externas não são permitidos)."
    )


def _safe_parse_xml(xml_bytes: bytes) -> ET.Element:
    """Parse XML strictly without DTDs, external entities, or entity expansion."""
    builder = ET.TreeBuilder()
    parser = expat.ParserCreate(None, "}")
    parser.buffer_text = True
    parser.StartDoctypeDeclHandler = _forbid_xml_construct
    parser.EntityDeclHandler = _forbid_xml_construct
    parser.UnparsedEntityDeclHandler = _forbid_xml_construct
    parser.NotationDeclHandler = _forbid_xml_construct
    parser.ExternalEntityRefHandler = _forbid_xml_construct

    def _start(tag: str, attrs: dict[str, str]) -> None:
        norm_tag = f"{{{tag}" if "}" in tag else tag
        norm_attrs = {(f"{{{k}" if "}" in k else k): v for k, v in attrs.items()}
        builder.start(norm_tag, norm_attrs)

    def _end(tag: str) -> None:
        norm_tag = f"{{{tag}" if "}" in tag else tag
        builder.end(norm_tag)

    parser.StartElementHandler = _start
    parser.EndElementHandler = _end
    parser.CharacterDataHandler = builder.data

    try:
        parser.Parse(xml_bytes, True)
    except expat.ExpatError as exc:
        raise ValueError(f"Arquivo de planilha corrompido (XML inválido): {exc}") from exc

    return builder.close()


def _excel_col_to_index(cell_ref: str) -> int | None:
    match = _CELL_COL_RE.match(cell_ref.strip())
    if not match:
        return None
    letters = match.group(1).upper()
    idx = 0
    for ch in letters:
        idx = idx * 26 + (ord(ch) - ord("A") + 1)
    return idx - 1


def _collect_xlsx_text_without_rph(elem: ET.Element) -> str:
    """Collect text inside <si> or <is> skipping phonetic <rPh> ruby annotations."""
    parts: list[str] = []

    def _walk(node: ET.Element) -> None:
        lname = _local_name(node.tag)
        if lname == "rPh":
            return
        if lname == "t":
            if node.text:
                parts.append(node.text)
            return
        for child in node:
            _walk(child)

    _walk(elem)
    return "".join(parts)


def _enriquecer_linha_com_hiperlinks(
    cells: list[str],
    row_links: list[tuple[int, str]],
    limpar_url_fn: Callable[[Any], str | None],
) -> tuple[list[str], str | None]:
    """Attach hyperlink URLs when visible cell text does not already contain a LinkedIn URL."""
    if not row_links:
        return cells, None

    if any(limpar_url_fn(c) is not None for c in cells):
        return cells, None

    col_idx, link_url = row_links[0]
    if col_idx >= len(cells):
        cells.extend([""] * (col_idx + 1 - len(cells)))

    texto = cells[col_idx].strip()
    if not texto or texto.lower() in GENERIC_LINK_LABELS:
        cells[col_idx] = link_url
        return cells, None

    # Cell holds a real label (e.g. the person's name) with a clickable LinkedIn link.
    return cells, link_url


def _ler_rels_map(
    zf: zipfile.ZipFile,
    rels_path: str,
    budget: _ZipReadBudget,
) -> dict[str, str]:
    if rels_path not in zf.namelist():
        return {}
    root = _safe_parse_xml(_read_zip_member(zf, rels_path, budget))
    rels: dict[str, str] = {}
    for elem in root:
        if _local_name(elem.tag) == "Relationship":
            rid = elem.attrib.get("Id", "").strip()
            target = elem.attrib.get("Target", "").strip()
            if rid and target:
                rels[rid] = target
    return rels


def _ler_abas_xlsx(
    zf: zipfile.ZipFile,
    limpar_url_fn: Callable[[Any], str | None],
) -> list[tuple[str, list[list[str]]]]:
    infos = zf.infolist()
    if len(infos) > MAX_ZIP_ENTRIES:
        raise ValueError("Arquivo .xlsx excede o número máximo seguro de entradas.")
    for info in infos:
        _validate_zip_member_name(info.filename)

    budget = _ZipReadBudget()
    names = set(zf.namelist())

    # 1. Shared Strings (optional)
    shared_strings: list[str] = []
    if "xl/sharedStrings.xml" in names:
        ss_root = _safe_parse_xml(_read_zip_member(zf, "xl/sharedStrings.xml", budget))
        for si in ss_root:
            if _local_name(si.tag) == "si":
                shared_strings.append(_collect_xlsx_text_without_rph(si))

    # 2. Worksheet order from workbook.xml + workbook.xml.rels
    sheets_to_read: list[tuple[str, str]] = []
    if "xl/workbook.xml" in names:
        wb_rels = _ler_rels_map(zf, "xl/_rels/workbook.xml.rels", budget)
        wb_root = _safe_parse_xml(_read_zip_member(zf, "xl/workbook.xml", budget))
        for elem in wb_root.iter():
            if _local_name(elem.tag) == "sheet":
                sheet_name = elem.attrib.get("name", "Planilha")
                rid = _get_attr_local(elem, "id")
                target = wb_rels.get(rid, "")
                if not target:
                    continue
                if target.startswith("/"):
                    resolved = target.lstrip("/")
                else:
                    resolved = posixpath.normpath(posixpath.join("xl", target))
                try:
                    resolved = _validate_zip_member_name(resolved)
                except ValueError:
                    continue
                if resolved in names:
                    sheets_to_read.append((sheet_name, resolved))

    if not sheets_to_read:
        for path in sorted(names):
            if path.startswith("xl/worksheets/") and path.endswith(".xml"):
                sheets_to_read.append((posixpath.basename(path), path))

    abas: list[tuple[str, list[list[str]]]] = []
    for sheet_name, sheet_path in sheets_to_read:
        rels_path = posixpath.join(
            posixpath.dirname(sheet_path),
            "_rels",
            posixpath.basename(sheet_path) + ".rels",
        )
        sheet_rels = _ler_rels_map(zf, rels_path, budget)
        ws_root = _safe_parse_xml(_read_zip_member(zf, sheet_path, budget))

        # Collect <hyperlinks> first (they appear after <sheetData> in OOXML)
        hyperlink_by_ref: dict[str, str] = {}
        for elem in ws_root.iter():
            if _local_name(elem.tag) == "hyperlink":
                ref = elem.attrib.get("ref", "").split(":", 1)[0].strip().upper()
                if not ref:
                    continue
                rid = _get_attr_local(elem, "id")
                target = sheet_rels.get(rid, "") or elem.attrib.get("location", "")
                if target:
                    hyperlink_by_ref[ref] = target

        raw_rows: list[tuple[list[str], str | None]] = []
        any_extra_link = False

        for elem in ws_root.iter():
            if _local_name(elem.tag) != "row":
                continue
            cells: list[str] = []
            row_links: list[tuple[int, str]] = []
            prev_col = -1

            for c_elem in elem:
                if _local_name(c_elem.tag) != "c":
                    continue
                cell_ref = c_elem.attrib.get("r", "").strip().upper()
                col_idx = _excel_col_to_index(cell_ref) if cell_ref else None
                if col_idx is None or col_idx < 0:
                    col_idx = prev_col + 1
                prev_col = col_idx

                if col_idx >= len(cells):
                    cells.extend([""] * (col_idx + 1 - len(cells)))

                cell_type = c_elem.attrib.get("t", "")
                val_text = ""
                formula_text = ""

                if cell_type == "inlineStr":
                    for child in c_elem:
                        if _local_name(child.tag) == "is":
                            val_text = _collect_xlsx_text_without_rph(child)
                            break
                elif cell_type == "e":
                    val_text = ""
                else:
                    v_text = ""
                    for child in c_elem:
                        lname = _local_name(child.tag)
                        if lname == "v" and child.text is not None:
                            v_text = child.text
                        elif lname == "f" and child.text is not None:
                            formula_text = child.text
                    if cell_type == "s":
                        try:
                            s_idx = int(v_text.strip())
                            if 0 <= s_idx < len(shared_strings):
                                val_text = shared_strings[s_idx]
                        except ValueError:
                            val_text = ""
                    else:
                        val_text = v_text

                cells[col_idx] = val_text

                if limpar_url_fn(val_text) is None:
                    h_url = hyperlink_by_ref.get(cell_ref, "")
                    limpa = limpar_url_fn(h_url) if h_url else None
                    if limpa is None and formula_text and "hyperlink" in formula_text.lower():
                        limpa = limpar_url_fn(formula_text)
                    if limpa is not None:
                        row_links.append((col_idx, limpa))

            while cells and not cells[-1].strip():
                cells.pop()
            if not cells and not row_links:
                continue

            enriched, extra_link = _enriquecer_linha_com_hiperlinks(
                cells, row_links, limpar_url_fn
            )
            if extra_link is not None:
                any_extra_link = True
            raw_rows.append((enriched, extra_link))

        if not raw_rows:
            continue

        if any_extra_link:
            base_width = max(len(r) for r, _ in raw_rows)
            final_rows: list[list[str]] = []
            for r, extra in raw_rows:
                padded = r + [""] * (base_width - len(r))
                padded.append(extra or "")
                final_rows.append(padded)
        else:
            final_rows = [r for r, _ in raw_rows]

        abas.append((sheet_name, final_rows))

    return abas


def _ler_abas_ods(
    zf: zipfile.ZipFile,
    limpar_url_fn: Callable[[Any], str | None],
) -> list[tuple[str, list[list[str]]]]:
    infos = zf.infolist()
    if len(infos) > MAX_ZIP_ENTRIES:
        raise ValueError("Arquivo .ods excede o número máximo seguro de entradas.")
    for info in infos:
        _validate_zip_member_name(info.filename)

    if "content.xml" not in zf.namelist():
        raise ValueError("Arquivo .ods inválido: 'content.xml' não encontrado.")

    budget = _ZipReadBudget()
    root = _safe_parse_xml(_read_zip_member(zf, "content.xml", budget))
    abas: list[tuple[str, list[list[str]]]] = []

    for table in root.iter():
        if _local_name(table.tag) != "table":
            continue
        sheet_name = _get_attr_local(table, "name", "Planilha")
        raw_rows: list[tuple[list[str], str | None]] = []
        any_extra_link = False

        for row_el in table:
            if _local_name(row_el.tag) != "table-row":
                continue
            try:
                row_repeat = max(1, int(_get_attr_local(row_el, "number-rows-repeated", "1")))
            except ValueError:
                row_repeat = 1

            cells: list[str] = []
            row_links: list[tuple[int, str]] = []

            for cell_el in row_el:
                lname = _local_name(cell_el.tag)
                if lname not in {"table-cell", "covered-table-cell"}:
                    continue
                try:
                    col_repeat = max(
                        1, int(_get_attr_local(cell_el, "number-columns-repeated", "1"))
                    )
                except ValueError:
                    col_repeat = 1

                paragraphs = [
                    "".join(p.itertext()).strip()
                    for p in cell_el
                    if _local_name(p.tag) == "p"
                ]
                cell_text = " ".join(p for p in paragraphs if p)

                cell_href: str | None = None
                if limpar_url_fn(cell_text) is None:
                    for desc in cell_el.iter():
                        if _local_name(desc.tag) == "a":
                            href = _get_attr_local(desc, "href")
                            limpa = limpar_url_fn(href) if href else None
                            if limpa is not None:
                                cell_href = limpa
                                break

                if not cell_text and cell_href is None:
                    # Cap repeated empty cells to avoid LibreOffice's 1024-column trailing runs
                    cells.extend([""] * min(col_repeat, 64))
                else:
                    repeat_count = min(col_repeat, 32)
                    for _ in range(repeat_count):
                        col_idx = len(cells)
                        cells.append(cell_text)
                        if cell_href is not None:
                            row_links.append((col_idx, cell_href))

            while cells and not cells[-1].strip():
                cells.pop()
            if not cells and not row_links:
                continue

            enriched, extra_link = _enriquecer_linha_com_hiperlinks(
                cells, row_links, limpar_url_fn
            )
            if extra_link is not None:
                any_extra_link = True
            for _ in range(min(row_repeat, 20)):
                raw_rows.append((list(enriched), extra_link))

        if not raw_rows:
            continue

        if any_extra_link:
            base_width = max(len(r) for r, _ in raw_rows)
            final_rows: list[list[str]] = []
            for r, extra in raw_rows:
                padded = r + [""] * (base_width - len(r))
                padded.append(extra or "")
                final_rows.append(padded)
        else:
            final_rows = [r for r, _ in raw_rows]

        abas.append((sheet_name, final_rows))

    return abas


def _escolher_melhor_aba(
    abas: list[tuple[str, list[list[str]]]],
    limpar_url_fn: Callable[[Any], str | None],
) -> list[list[str]]:
    if not abas:
        return []
    for _sheet_name, rows in abas:
        for row in rows[:200]:
            if any(limpar_url_fn(cell) is not None for cell in row):
                return rows
    for _sheet_name, rows in abas:
        if rows:
            return rows
    return []


def _ler_linhas_delimitadas(
    path: Path,
    limpar_url_fn: Callable[[Any], str | None],
) -> list[list[str]]:
    with path.open("rb") as f:
        prefix = f.read(4)

    if prefix.startswith((b"\xff\xfe", b"\xfe\xff")):
        encodings = ("utf-16", "utf-8-sig", "utf-8", "cp1252", "latin-1")
    else:
        encodings = ("utf-8-sig", "utf-8", "cp1252", "latin-1", "utf-16")

    sep_options: tuple[dict[str, Any], ...] = (
        {"sep": ","},
        {"sep": ";"},
        {"sep": "\t"},
        {"sep": "|"},
        {"sep": None, "engine": "python"},
    )

    ultimo_erro: Exception | None = None
    melhor_multi: pd.DataFrame | None = None
    melhor_single: pd.DataFrame | None = None

    for encoding in encodings:
        for extra_kw in sep_options:
            try:
                df = pd.read_csv(
                    path,
                    header=None,
                    dtype=str,
                    keep_default_na=False,
                    on_bad_lines="skip",
                    encoding=encoding,
                    **extra_kw,
                )
            except Exception as exc:
                ultimo_erro = exc
                continue

            if df.empty:
                continue

            has_linkedin = any(
                limpar_url_fn(val) is not None
                for row in df.head(50).itertuples(index=False)
                for val in row
            )

            if df.shape[1] >= 2 and has_linkedin:
                return df.values.tolist()
            if df.shape[1] >= 2 and melhor_multi is None:
                melhor_multi = df
            elif df.shape[1] == 1 and has_linkedin and melhor_single is None:
                melhor_single = df

    if melhor_single is not None:
        return melhor_single.values.tolist()
    if melhor_multi is not None:
        return melhor_multi.values.tolist()

    raise ValueError(f"Falha ao ler a planilha '{path.name}': {ultimo_erro}")


def _deduplicar_cabecalhos(raw_headers: list[str]) -> list[str]:
    vistos: set[str] = set()
    resultado: list[str] = []
    for idx, cell in enumerate(raw_headers):
        base = re.sub(r"\s+", " ", str(cell)).strip() or f"COLUNA_{idx + 1}"
        nome = base
        if nome.lower() in vistos:
            nome = f"{base}_{idx + 1}"
        vistos.add(nome.lower())
        resultado.append(nome)
    return resultado


def montar_dataframe_normalizado(
    rows: list[list[str]],
    limpar_url_fn: Callable[[Any], str | None],
) -> pd.DataFrame:
    """Detecta automaticamente linha de cabeçalho (ou ausência dele) e retorna DataFrame limpo."""
    cleaned: list[list[str]] = []
    for raw_row in rows:
        row = [re.sub(r"\s+", " ", str(c)).strip() for c in raw_row]
        while row and not row[-1]:
            row.pop()
        if any(row):
            cleaned.append(row)

    if not cleaned:
        raise ValueError("A planilha selecionada está vazia.")

    num_cols = max(len(r) for r in cleaned)
    padded = [r + [""] * (num_cols - len(r)) for r in cleaned]

    first_url_row: int | None = None
    for idx, row in enumerate(padded):
        if any(limpar_url_fn(cell) is not None for cell in row):
            first_url_row = idx
            break

    if first_url_row == 0:
        # Planilha sem linha de cabeçalho: a linha 0 já é o primeiro contato.
        headers = [f"COLUNA_{i + 1}" for i in range(num_cols)]
        data_rows = padded
    elif first_url_row is not None and first_url_row >= 1:
        # A linha imediatamente anterior ao primeiro perfil é o cabeçalho real
        # (ignora títulos/banners decorativos nas linhas acima).
        headers = _deduplicar_cabecalhos(padded[first_url_row - 1])
        data_rows = padded[first_url_row:]
    else:
        headers = _deduplicar_cabecalhos(padded[0])
        data_rows = padded[1:]

    return pd.DataFrame(data_rows, columns=headers, dtype=str).fillna("")


def carregar_planilha_flexivel(
    path: Path,
    limpar_url_fn: Callable[[Any], str | None],
) -> pd.DataFrame:
    """Carrega .xlsx, .ods, .csv, .tsv ou .txt em um DataFrame normalizado."""
    if not path.exists() or not path.is_file():
        raise FileNotFoundError(f"Arquivo de planilha não encontrado: {path}")

    if path.stat().st_size > MAX_SPREADSHEET_SIZE_BYTES:
        raise ValueError("A planilha excede o limite de 10 MB.")

    with path.open("rb") as f:
        head = f.read(8)

    if not head:
        raise ValueError("A planilha selecionada está vazia.")

    suffix = path.suffix.lower()
    if head.startswith(OLE2_XLS_MAGIC):
        raise ValueError(
            "Formato Excel antigo (.xls 97-2003) detectado. No Excel, clique em "
            "'Salvar como' e escolha 'Pasta de Trabalho do Excel (.xlsx)' ou 'CSV UTF-8 (.csv)'."
        )

    if head.startswith(ZIP_MAGIC):
        try:
            with zipfile.ZipFile(path, "r") as zf:
                names = set(zf.namelist())
                if "content.xml" in names:
                    abas = _ler_abas_ods(zf, limpar_url_fn)
                elif "xl/workbook.xml" in names or any(
                    n.startswith("xl/worksheets/") for n in names
                ):
                    abas = _ler_abas_xlsx(zf, limpar_url_fn)
                else:
                    raise ValueError(
                        "Arquivo compactado não reconhecido como planilha .xlsx ou .ods."
                    )
        except zipfile.BadZipFile as exc:
            raise ValueError(
                f"O arquivo '{path.name}' está corrompido ou não é uma planilha válida."
            ) from exc

        rows = _escolher_melhor_aba(abas, limpar_url_fn)
        return montar_dataframe_normalizado(rows, limpar_url_fn)

    if suffix in {".xlsx", ".ods"}:
        raise ValueError(
            f"O arquivo '{path.name}' não é uma planilha {suffix} válida."
        )

    if suffix == ".xls":
        raise ValueError(
            "Formato Excel antigo (.xls 97-2003) não suportado diretamente. "
            "Salve como '.xlsx' ou '.csv'."
        )

    rows = _ler_linhas_delimitadas(path, limpar_url_fn)
    return montar_dataframe_normalizado(rows, limpar_url_fn)
