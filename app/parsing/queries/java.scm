; Java Tree-sitter extraction queries

; Package declaration
(package_declaration) @package.decl

; Import declarations
(import_declaration) @import.decl

; Classes
(class_declaration
  name: (identifier) @class.name
  superclass: (superclass)? @class.super
  interfaces: (super_interfaces)? @class.interfaces
  body: (class_body) @class.body) @class.def

; Interfaces
(interface_declaration
  name: (identifier) @interface.name
  body: (interface_body) @interface.body) @interface.def

; Enums
(enum_declaration
  name: (identifier) @enum.name
  body: (enum_body) @enum.body) @enum.def

; Constructors
(constructor_declaration
  name: (identifier) @ctor.name
  parameters: (formal_parameters) @ctor.params
  body: (constructor_body) @ctor.body) @ctor.def

; Methods (both concrete and interface declarations)
(method_declaration
  type: (_) @method.return_type
  name: (identifier) @method.name
  parameters: (formal_parameters) @method.params) @method.def

; Fields
(field_declaration
  type: (_) @field.type
  declarator: (variable_declarator
    name: (identifier) @field.name)) @field.decl

; Method invocations (syntactic only)
(method_invocation
  object: (_)? @call.object
  name: (identifier) @call.name) @call.expr

; Parse errors
(ERROR) @parse.error
