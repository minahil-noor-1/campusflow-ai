"""Targeted compatibility handling for RDFLib 7.2's older pyparsing calls."""
import warnings
from pyparsing import PyparsingDeprecationWarning


def configure_rdflib_warnings() -> None:
    # Those deprecated method aliases still work. Only these dependency-origin
    # messages are filtered; application warnings and every error remain visible.
    for module in (r"^rdflib\.plugins\.sparql(?:\..*)?$",r"^pyparsing\.util$"):
        warnings.filterwarnings("ignore",
            message=r"^'(?:setParseAction|setName|addParseAction|leaveWhitespace|delimitedList|parseString|parseAll)' deprecated - use ",
            category=PyparsingDeprecationWarning,module=module)
