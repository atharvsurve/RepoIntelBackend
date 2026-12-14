; Python Tree-sitter extraction queries

; Classes (with optional base classes)
(class_definition
  name: (identifier) @class.name
  superclasses: (argument_list)? @class.bases
  body: (block) @class.body) @class.def

; Functions and methods (including async def)
(function_definition
  name: (identifier) @func.name
  parameters: (parameters) @func.params
  return_type: (type)? @func.return_type
  body: (block) @func.body) @func.def

; Decorators wrapping class or function definitions
(decorated_definition
  (decorator) @decorator.item
  definition: (_) @decorator.target) @decorator.def

; Class-body typed or assigned fields
(class_definition
  body: (block
    (expression_statement
      (assignment
        left: (identifier) @class_field.name
        type: (type)? @class_field.type) @class_field.assign)))

; Instance fields assigned via self.<attr>
(assignment
  left: (attribute
    object: (identifier) @self_field.obj
    attribute: (identifier) @self_field.name)
  type: (type)? @self_field.type) @self_field.assign

; Standard imports: import a, import a.b as c
(import_statement) @import.stmt

; From imports: from pkg.mod import x as y, from . import z
(import_from_statement) @import_from.stmt

; Call expressions (syntactic only; resolved later with confidence tracking)
(call
  function: (_) @call.target) @call.expr

; Parse errors for tolerant partial parsing
(ERROR) @parse.error
