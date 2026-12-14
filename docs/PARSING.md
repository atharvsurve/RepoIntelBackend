# Parsing Pipeline (`app/parsing/`)

RepoIntel uses Tree-sitter grammar packages with declarative `.scm` query files (`app/parsing/queries/`) to extract deterministic, language-agnostic symbols, imports, and syntactic relationships.

## Symbol Model & Stable IDs

Every extracted entity produces a `Symbol` with:
- `id`: 24-char SHA-256 hex digest of `language|file_path|symbol_type|qualified_name|signature`
- `qualified_name`: dotted hierarchy (`package_or_module.Class.method`)
- `signature`: normalized header including parameters and return type so overloaded methods (e.g., in Java) and duplicate method names across classes never collide
- `start_line` / `end_line`: 1-indexed inclusive line span (including decorators/annotations)

## Syntactic Relationships vs. Semantic Accuracy

Tree-sitter captures syntactic calls and base types without full type resolution. Every `RawRelationship` explicitly records:
- `confidence` (`0.0` to `1.0`)
- `resolution_status` (`unresolved` during parsing; updated to `resolved`, `ambiguous`, or `external` during graph resolution)

## Error Tolerance

Tree-sitter recovers around syntax errors (`ERROR` nodes). `ParseResult` records `has_syntax_errors = True` and error positions while preserving all valid symbols elsewhere in the file.

## Language Support

- **Python (`app/parsing/python_parser.py`, `queries/python.scm`):** Extracts modules, classes, superclasses, functions/async functions, methods, decorators, parameters, return types, docstrings, class/instance (`self.`) fields, imports, and syntactic calls.
- **Java (`app/parsing/java_parser.py`, `queries/java.scm`):** Extracts packages, classes, interfaces, enums, `extends`/`implements`, constructors, overloaded methods (disambiguated by full parameter signatures in symbol IDs), fields, annotations, Javadoc comments, imports, and syntactic method invocations.

