# Policy Engine — Module Interfaces and Shared Schemas

**Status:** Phase 3 design baseline with Phase 9 normalization/clause candidates and Phase 10 evidence-linked section hierarchy implemented and persisted as structured JSON in the document extraction result. Relational clause/version persistence, classification, review, and publication contracts remain proposals.

## 1. Contract rules

- Cross-module inputs and outputs are typed Pydantic v2 models or explicit protocols.
- Boundary models reject unexpected keys (`extra="forbid"`), validate identifiers/enums, and preserve source strings without trimming or normalization.
- Normalized/search text is a separate field with an origin mapping.
- Every derived clause/attribute has evidence references to a source document and one or more one-based pages.
- Provider output is a candidate until schema, evidence, and semantic validation pass.
- Do not let provider-specific response objects leak beyond their adapter.

## 2. Shared Pydantic schema proposals

The fragments below show the common shape. They are interface examples, not ready-to-migrate database models.

### Enumerations

```python
from enum import StrEnum

class ClauseCategory(StrEnum):
    COVERAGE = "Coverage"
    EXCLUSION = "Exclusion"
    WAITING_PERIOD = "Waiting period"
    PRE_EXISTING_DISEASE = "Pre-existing disease"
    SUB_LIMIT = "Sub-limit"
    CO_PAYMENT = "Co-payment"
    DEDUCTIBLE = "Deductible"
    ELIGIBILITY = "Eligibility"
    PREAUTHORIZATION = "Preauthorization"
    CLAIM_PROCESS = "Claim process"
    RENEWAL = "Renewal"
    DEFINITION = "Definition"
    EXCEPTION = "Exception"
    OTHER = "Other"
```

Category cardinality is unresolved. The current proposal is one required primary category plus zero or more secondary categories.

### Document and page evidence

```python
class DocumentIdentity(BaseModel):
    document_id: UUID
    filename: str
    sha256: str
    mime_type: Literal["application/pdf"]
    page_count: int = Field(gt=0)

class PageTextEvidence(BaseModel):
    document_id: UUID
    page_number: int = Field(ge=1)
    extraction_method: Literal["text", "ocr", "text_and_ocr"]
    selectable_text: str
    ocr_text: str | None = None
    page_width: float | None = Field(default=None, gt=0)
    page_height: float | None = Field(default=None, gt=0)
    extractor_version: str
    ocr_provider: str | None = None
    ocr_confidence: Decimal | None = Field(default=None, ge=0, le=1)
```

`PageTextEvidence` extends the existing `PolicyPageEvidence`; the existing model currently has only page number, extraction method, selectable text, and optional OCR text.

### Policy identity and version

```python
class PolicyVersionRef(BaseModel):
    insurer_id: UUID
    product_id: UUID
    policy_id: UUID
    policy_version_id: UUID
    uin: str | None = None
    version_label: str | None = None
    effective_from: date | None = None
    effective_to: date | None = None
```

The UIN/version/effective dates are nullable until sourced and verified. Do not infer the effective date from PDF metadata or a UIN.

### Sections, evidence, and attributes

```python
class SectionNode(BaseModel):
    section_id: UUID
    parent_section_id: UUID | None = None
    heading: str | None = None
    numbering: str | None = None
    source_document_id: UUID
    page_start: int = Field(ge=1)
    page_end: int = Field(ge=1)
    source_text_spans: list["TextSpan"]

class TextSpan(BaseModel):
    page_number: int = Field(ge=1)
    start_offset: int | None = Field(default=None, ge=0)
    end_offset: int | None = Field(default=None, ge=0)
    bbox: tuple[float, float, float, float] | None = None
    excerpt: str | None = None

class ClauseEvidence(BaseModel):
    evidence_id: UUID
    document_id: UUID
    page_number: int = Field(ge=1)
    source_span: TextSpan | None = None
    evidence_kind: Literal["selectable_text", "ocr_text", "table_cell", "page_image"]

class StructuredAttribute(BaseModel):
    name: str
    value: str | Decimal | bool | date | None
    unit: str | None = None
    currency: str | None = None
    basis: str | None = None
    condition: str | None = None
    evidence_ids: list[UUID] = Field(min_length=1)
```

An evidence excerpt may be stored in a secured internal record if required for validation/review. API exposure, retention, and access scope require product/security approval.

### Implemented Phase 9–10 structure contracts

The structure pipeline exposes these contracts; the registered-document service
serializes the `analyze_policy_structure` result into
`PolicyDocument.extraction_result["structure"]`:

```python
normalize_extraction(extraction: PDFExtractionResult) -> NormalizedPolicyDocument
detect_sections(document: NormalizedPolicyDocument) -> SectionDetectionResult
segment_clauses(
    document: NormalizedPolicyDocument,
    sections: SectionDetectionResult,
) -> list[ClauseCandidateDraft]
analyze_policy_structure(
    extraction: PDFExtractionResult,
) -> HierarchicalPolicyStructureResult
build_section_tree(
    document: NormalizedPolicyDocument,
    sections: SectionDetectionResult,
    clauses: list[ClauseCandidateDraft],
) -> SectionTree
```

`NormalizedPageText` keeps raw selected text (`PDF_TEXT` or OCR), normalized
text, page-level source offsets, and a compact map from normalized characters
to the selected raw page text. Each `NormalizedTextBlock` retains its raw and
normalized block text, bounding box, and offsets into the native PDF page text;
blocks without a reliable match have null offsets and an explicit review issue.
OCR selection never causes native text to be overwritten.

Line wrapping is normalized conservatively: whitespace is collapsed, ordinary
wrapped lines are joined, hyphenated words retain their hyphen, and blank
paragraphs, numbered/bulleted item starts, and detected headings remain
separate. Repeated headers/footers are candidates only for native-text blocks
within the top/bottom 20% of pages with usable geometry. A matching element is
removed from normalized text only if it occurs on at least three eligible
pages and at least 80% of eligible native-text pages; raw text is never edited.
The removed block numbers, occurrences, and confidence are returned with the
document.

`SourceTextSpan` records one-based page number, source kind, offsets, and the
original excerpt. The detector combines explicit heading patterns, numbering,
standalone text-block geometry, document order, and limited cross-page
continuation handling. It recognizes document titles, section/subsection
headings, definition sections, annexures, schedules, and ambiguous numbered
headings. Ambiguous numbering retains a review reason.

`SectionTree` uses typed nodes (`DOCUMENT_TITLE`, `SECTION`, `SUBSECTION`,
`DEFINITION_SECTION`, `ANNEXURE`, `SCHEDULE`, `CLAUSE`, and `SUBCLAUSE`) with
original numbering, parent IDs, page ranges, source spans, confidence where
available, review reasons, and children. Matching section-heading/clause
candidates are reconciled to avoid duplicate nodes while retaining clause
draft evidence in the analysis result. Headings split across pages retain a
source span for each fragment. The registered-document service persists the
normalized pages, section candidates, clause drafts, issues, and tree under
`extraction_result.structure`. Clause drafts remain unclassified and
review-required, and are not published. Table rows remain separate evidence
until row-to-clause semantics are defined.

### Clause candidate, validation, relation, and review

```python
class ClauseCandidate(BaseModel):
    clause_id: UUID
    policy_version_id: UUID
    section_id: UUID | None = None
    clause_number: str | None = None
    original_text: str = Field(min_length=1)
    normalized_text: str | None = None
    primary_category: ClauseCategory
    secondary_categories: list[ClauseCategory] = Field(default_factory=list)
    attributes: list[StructuredAttribute] = Field(default_factory=list)
    evidence: list[ClauseEvidence] = Field(min_length=1)
    extraction_confidence: Decimal | None = Field(default=None, ge=0, le=1)
    validation_status: Literal["pending", "valid", "invalid", "needs_review"]
    review_status: Literal["not_reviewed", "in_review", "approved", "rejected"]

class ClauseRelation(BaseModel):
    source_clause_id: UUID
    target_clause_id: UUID | None = None
    unresolved_reference: str | None = None
    relation_type: Literal["references", "defines", "exception_to", "depends_on"]
    resolution_status: Literal["resolved", "unresolved", "needs_review"]
    evidence: list[ClauseEvidence] = Field(min_length=1)

class ReviewDecision(BaseModel):
    decision: Literal["approve", "reject", "edit"]
    reviewer_id: UUID
    reason: str | None = None
    replacement_text: str | None = None
```

Cross-field validators must enforce: an approved clause has successful validation and an authorized review event; a rejected/edited clause retains its prior candidate and audit history; an evidence page is within the source document page count; an attribute cannot exist without evidence.

## 3. Module protocols

All interfaces below are proposed ports. Implementations should be injected/configured, not imported directly by orchestration code.

```python
class OCRProvider(Protocol):
    def recognize(self, page: RenderedPage) -> OCRPageResult: ...

class PDFExtractor(Protocol):
    def extract(self, source: StoredDocument) -> DocumentText: ...

class LayoutAnalyzer(Protocol):
    def analyze(self, document: DocumentText) -> LayoutAnalysis: ...

class SectionDetector(Protocol):
    def detect(self, layout: LayoutAnalysis, hints: AdapterHints) -> SectionTree: ...

class ClauseSegmenter(Protocol):
    def segment(self, sections: SectionTree) -> list[ClauseCandidateDraft]: ...

class ClauseClassifier(Protocol):
    def classify(self, candidate: ClauseCandidateDraft, context: ClauseContext) -> ClassificationResult: ...

class AttributeExtractor(Protocol):
    def extract(self, candidate: ClauseCandidateDraft, context: ClauseContext) -> AttributeExtractionResult: ...

class RelationshipExtractor(Protocol):
    def extract(self, clauses: list[ClauseCandidate]) -> list[ClauseRelation]: ...

class StructuredLLMProvider(Protocol):
    def generate(self, request: StructuredPrompt, response_model: type[BaseModel]) -> BaseModel: ...

class PolicyRepository(Protocol):
    def save_candidate(self, candidate: ClauseCandidate) -> None: ...
    def get_version(self, policy_version_id: UUID) -> PolicyVersionRecord: ...
    def record_review(self, decision: ReviewDecision, clause_id: UUID) -> ReviewEvent: ...

class DocumentStore(Protocol):
    def put(self, source: BinaryIO, metadata: UploadMetadata) -> StoredDocument: ...
    def open(self, document_id: UUID) -> BinaryIO: ...

class InsurerDocumentAdapter(Protocol):
    def matches(self, metadata: DocumentMetadata) -> bool: ...
    def hints(self, metadata: DocumentMetadata) -> AdapterHints: ...
```

The current implementation uses `OCRProvider.extract_text(image: bytes, *, page_number: int) -> str`. An adapter can bridge this signature to the richer future `recognize` contract without changing the existing provider.

## 4. Responsibilities and contracts

| Module | Input | Output | Error/side-effect boundary |
|---|---|---|---|
| Ingestion service | Upload stream + metadata + actor | `DocumentIdentity`, `ExtractionJob` | Validates and stores source; no clause writes. |
| PDF extractor | Immutable `StoredDocument` | Ordered `DocumentText`/`PageTextEvidence` | Raises typed corrupt/encrypted/unsupported PDF errors. |
| OCR adapter | Rendered page | `OCRPageResult` | Provider errors carry page and provider IDs, not source text. |
| Layout/table analyzer | Page evidence | Blocks, table candidates, geometry | Uncertain layout is a reviewable candidate. |
| Section detector | Layout + adapter hints | Hierarchical `SectionTree` | Returns confidence and source spans. |
| Clause segmenter | Sections | Candidate clause drafts | Every draft maps to at least one source span. |
| Classifier/attribute extractor | Candidate + limited context | Typed candidate classification/attributes | Does not set approval state. |
| Relationship extractor | Candidate clauses | Proposed `ClauseRelation` records | Ambiguous targets remain unresolved. |
| Validator | Typed candidate + source | `ValidationResult` and issues | Invalid candidate is not publishable. |
| Review service | Candidate ID + authenticated reviewer decision | Append-only `ReviewEvent` and updated review state | Enforces reviewer permission and state transition. |
| Repository | Domain records/events | Persisted records | Enforces uniqueness, transactions, and version integrity. |
| Query/search | Filters + caller permission | Approved versioned results by default | Never falls back to another version silently. |

## 5. State vocabularies

Keep independent state fields rather than one overloaded status:

- **Document ingestion:** `received`, `validating`, `stored`, `rejected`.
- **Extraction job:** `queued`, `running`, `succeeded`, `failed`, `cancelled`.
- **Validation:** `pending`, `valid`, `invalid`, `needs_review`.
- **Human review:** `not_reviewed`, `in_review`, `approved`, `rejected`.
- **Publication:** `unpublished`, `published`, `retired`.

The exact state transitions and reviewer roles are subject to approval. AI/provider completion can only change extraction/job state, never human review or publication state.

## 6. Insurer adapter contract

The registry chooses an adapter using verified metadata, not content guesses alone. `AdapterHints` may contain section aliases, numbering patterns, layout/table hints, and source metadata locators. Each hint records adapter ID/version and confidence. The generic adapter is the required fallback. An adapter failure must not silently switch to another insurer-specific adapter; report the selected adapter and error.

