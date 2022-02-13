#!/usr/bin/env python3
"""A convenience CSV handler"""
import csv
import sys
import argparse
import re
import os
import math

from general.procs import ProcInfo
from general.fileprogress import MultiFileProgress, FileProgressBar

csv.field_size_limit(2**32)


class CSVException(ValueError):
    pass


class CSVRowCriteriaParseException(CSVException):
    pass


class CSVRowCriteria:

    SPECIAL_CHARS = ['~', '=', '<', '>', '!']
    SPECIAL_FUNCS_MAPPER = {
        "startswith": "startswith", "starts": "startswith", "endswith": "endswith",
        "ends": "endswith", "cont": "contains", "contains": "contains",
    }
    SPECIAL_RE = re.compile('.*[' + ''.join(SPECIAL_CHARS) + '].*')
    SPECIAL_FUNCS_RE_STR = '(' + '|'.join(SPECIAL_FUNCS_MAPPER.keys()) + ')'
    QUOTED_RE = re.compile(r'^\s*(["\'])([^\1]+?)\1\s*(.*)$')
    UNQUOTED_RE = re.compile(r'^\s*(.*?)\s*([~=<>!].*|[^~=<>!]*)$')
    CONDITION_SYMBOL_RE = re.compile(r'^\s*([^~=<>!]+|)(==|!=|<=|>=|~=|~!|=|<|>)\s*(.*)$')
    CONDITION_LONG_RE = re.compile(r'^\s*(!?)\s*' + SPECIAL_FUNCS_RE_STR + r'\s*(\()\s*(.*?)\s*(\))\s*')
    raise_exceptions = False

    def exception(self, msg):
        if self.raise_exceptions:
            raise CSVRowCriteriaParseException(msg)
        return self._parent.fatal(msg)

    def __init__(self, parent, criteria, negate, missing_error):
        self._parent = parent
        self._criteria = criteria
        self._negate = negate
        self._missing_error = missing_error
        self._condition = None
        self._first_val_is_idx = None
        self._first_part = None
        self._first_quoted = None
        self._first_val = None
        self._function = None
        self._reg = None
        self._rest = None
        self._second_val_is_idx = None
        self._second_part = None
        self._second_quoted = None
        self._second_val = None
        self._debug = getattr(self._parent.args, 'debug_on', False)
        self._is_num = False
        if not self._parse_criteria():
            return self.exception(f"Failed to process match criteria '{self._criteria}'.")
        pass

    def _set_col_or_val(self, what, dest, quoted, try_num):
        """Set parameters based on criteria.

        This is an internal method.

        Args:
            what: The thing to try to convert
            dest (str): The destination attribute
            try_num (bool): Should we check to see if it's a number?
        Returns:
            `None`
        Raises:
            Nothing
        """
        if quoted:
            # Quoted values do not get converted.
            setattr(self, dest, what)
            setattr(self, dest + '_is_idx', False)
            return
        # Strip whitespce in unquoted
        what = what.strip()
        # If we should try to see if "what" is a number, do it first.
        if try_num:
            try:
                # If it contains a ".", try converting to a float (rather than
                # nesting try/except)
                if "." in what:
                    num = float(what)
                else:
                    num = int(what)
                    pass
                self._is_num = True
                setattr(self, dest, num)
                setattr(self, dest + '_is_idx', False)
                return
            except ValueError:
                pass
            pass
        # If we got here, it's either not a number or we were not supposed to
        # try to convert it. Try to convert to a column index without raising
        # errors.
        idx = self._parent.header.hdr2idx(what, False)
        # If it's not an index, they it's just a bare value.
        if idx is None:
            setattr(self, dest, what)
            setattr(self, dest + '_is_idx', False)
            return
        setattr(self, dest, idx)
        setattr(self, dest + '_is_idx', True)
        return

    def _parse_next(self, rest):
        m = self.QUOTED_RE.search(rest)
        if m:
            quoted, first, rest = bool(m.group(1)), m.group(2), m.group(3)
            if self._debug:
                self.debug(f" Matched QUOTED_RE r'{self.QUOTED_RE.pattern}': input=\"{rest}\"; Return: quoted={quoted}, match=\"{first}\", rest=\"{rest}\"")
                pass
            return quoted, first, rest
        if self._debug:
            self.debug(f" NO Match QUOTED_RE r'{self.QUOTED_RE.pattern}': input=\"{rest}\"")
            pass
        if not self.SPECIAL_RE.match(rest):
            if self._debug:
                self.debug(f" NO Match SPECIAL_RE r'{self.SPECIAL_RE.pattern}': input=\"{rest}\"; Return: quoted=False, match=\"{rest}\", rest=\"\"")
                pass
            return False, rest, ""
        if self._debug:
            self.debug(f" Match SPECIAL_RE r'{self.SPECIAL_RE.pattern}'")
            pass
        m = self.UNQUOTED_RE.search(rest)
        if m:
            first, rest = m.group(1), m.group(2)
            if self._debug:
                self.debug(
                    f" Matched UNQUOTED_RE r'{self.UNQUOTED_RE.pattern}': input=\"{rest}\"; Return: quoted=False, match=\"{first}\", rest=\"{rest}\""
                )
                pass
            return False, first, rest
        self._pinfo()
        self._parent.error(f"While parsing '{rest}'.")
        self._parent.error(f" - No quoted strings matching r'{self.QUOTED_RE.pattern}'.")
        self._parent.error(f" - No symbols matching r'{self.SPECIAL_RE.pattern}'.")
        self._parent.error(f" - No non-quoted string matching r'{self.UNQUOTED_RE.pattern}'.")
        return self.exception(
            f"Syntax error in condition '{self._criteria}':\n"
            f" - Unable to parse '{rest}'."
        )

    def _parse_condition(self, rest):
        m = self.CONDITION_SYMBOL_RE.search(rest)
        if m:
            negate, start, condition, rest = False, m.group(1), m.group(2), m.group(3)
            if start:
                self._pinfo()
                return self.exception(f"Syntax error in condition '{self._criteria}': Found '{start}' before '{condition}'. Unterminated quote?")
            return negate, condition, rest
        m = self.CONDITION_LONG_RE.search(rest)
        if m:
            negate, verb, paren, rest = bool(m.group(1)), m.group(2), m.group(3), m.group(4)
            if not paren:
                self._pinfo()
                return self.exception(
                    f"Syntax error in condition '{self._criteria}': '{verb}' "
                    f"requires parentheses [e.g., {verb}('something')]. {[negate, verb, paren, rest]}"
                )
            return negate, verb, rest
        self._pinfo()
        self._parent.error(f"ERROR: Did not match re: {self.CONDITION_SYMBOL_RE.pattern}")
        self._parent.error(f"ERROR: Did not match re: {self.CONDITION_LONG_RE.pattern}")
        return self.exception(f"Syntax error in condition '{self._criteria}': Unable to parse '{rest}'.")

    def _pinfo(self):
        if self._debug:
            self.debug(
                f"CSVRowCriteria('{self._criteria}') - Must{' NOT' if self._negate else ''} Match:\n"
                f" -- first_part ............. '{self._first_part}' Quoted: {self._first_quoted}\n"
                f" -- first_val .............. '{self._first_val}' Is Idx: {self._first_val_is_idx}\n"
                f" -- condition .............. '{self._condition}'\n"
                f" -- second_part ............ '{self._second_part}' Quoted: {self._second_quoted}\n"
                f" -- second_val ............. '{self._second_val}' Is Idx: {self._second_val_is_idx}\n"
                f" -- second_is_num .......... {self._is_num}\n"
                f" -- remainder .............. '{self._rest}'"
            )
            pass
        return self

    def _parse_criteria(self):
        """Try to process this as the first type of condition."""
        self._rest = self._criteria
        if self._debug:
            self.debug(f"After self._parse_next({self._rest})")
            pass
        self._first_quoted, self._first_part, self._rest = self._parse_next(self._rest)
        self._pinfo()
        if self._debug:
            self.debug(f"After self._parse_condition({self._rest})")
            pass
        self._negate, self._condition, self._rest = self._parse_condition(self._rest)
        self._pinfo()
        if self._debug:
            self.debug(f"After self._parse_next({self._rest})")
            pass
        self._second_quoted, self._second_part, self._rest = self._parse_next(self._rest)
        self._pinfo()
        if self._rest:
            self._pinfo()
            return self.exception(f"Syntax error in condition '{self._criteria}': Don't know what to do with trailing '{self._rest}'.")
        self._set_col_or_val(self._first_part, '_first_val', self._first_quoted, try_num=False)
        self._set_col_or_val(self._second_part, '_second_val', self._second_quoted, try_num=True)
        if self._debug:
            self._pinfo()
            pass
        functions = {
            "=": self.eq, "==": self.eq, ">": self.gt, "<": self.lt, "<=": self.lteq,
            ">=": self.gteq, "!=": self.ne, "~=": self.re_match, "~!": self.not_re_match,
            "startswith": self.startswith, "endswith": self.endswith, "contains": self.contains,
        }
        if self._condition not in functions:
            self.exception(f"I don't understand conditional '{self._condition}'. Getting this message suggests a bug.")
            pass
        self._function = functions[self._condition]
        if self._condition in {"~=", "~!"}:
            if self._second_val_is_idx:
                return self.exception(
                    f"Cannot have a column ('{self._first_part}') in a regular expression match: "
                    f"'{self._criteria}'"
                )
            self._reg = re.compile(self._second_val)
            pass
        return True

    def _get_check_val(self, row, is_idx, val):
        if is_idx:
            if val >= len(row):
                if self._missing_error:
                    raise IndexError(f"Index {val} is out of range for {row}.")
                return None
            return row[val]
        return val

    def check(self, row):
        """Check if the row meets the match criteria."""
        if self._debug:
            # self.debug(f"Checking {row}.")
            pass
        a = self._get_check_val(row, self._first_val_is_idx, self._first_val)
        if self._is_num:
            try:
                if "." in a:
                    a = float(a)
                else:
                    a = int(a)
                    pass
            except ValueError:
                if self._negate:
                    return True
                return False
            pass
        b = self._get_check_val(row, self._second_val_is_idx, self._second_val)
        if self._debug:
            self.debug(f"Checking a={type(a).__name__}({a}), b={type(b).__name__}({b}), condition={self._condition}, is_num={self._is_num}.")
            pass
        if self._negate:
            return not self._function(a, b)
        return self._function(a, b)

    def lt(self, a, b):
        return a < b

    def gt(self, a, b):
        return a > b

    def lteq(self, a, b):
        return a <= b

    def gteq(self, a, b):
        return a >= b

    def eq(self, a, b):
        return a == b

    def ne(self, a, b):
        return a != b

    def startswith(self, a, b):
        try:
            return a.startswith(b)
        except AttributeError:
            pass
        return False

    def endswith(self, a, b):
        try:
            return a.endswith(b)
        except AttributeError:
            pass
        return False

    def contains(self, a, b):
        try:
            return b in a
        except TypeError:
            pass
        return False

    def not_startswith(self, a, b):
        try:
            return not a.startswith(b)
        except AttributeError:
            pass
        return True

    def not_endswith(self, a, b):
        try:
            return not a.endswith(b)
        except AttributeError:
            pass
        return True

    def not_contains(self, a, b):
        try:
            return b not in a
        except TypeError:
            pass
        return True

    def re_match(self, a):
        return bool(self._reg.search(a))

    def not_re_match(self, a):
        return not bool(self._reg.search(a))

    pass

    @classmethod
    def help_text(cls):
        return (f"""Generally:
    FIRST_THING COMPARISON SECOND_THING
    FIRST_THING [!]FUNCTION( SECOND_THING )
Where:
FIRST_THING if enclosed in double or single quotes is considered s string
    leteral, if it's the name of a column header, it refers to the contents
    of that column, and if it's an integer it is interpreted as potentially
    being the index (starting at zero) of a column.
SECOND_THING is much like FIRST_THING, except that if it is a number,
    whether a float or and integer, it is assumed to be a numeric literal
    in stead of a column index.
COMPARISON is one of =, ==, >, <, >=, <=, !=, ~=, or ~!
FUNCTION is one of {', '.join(sorted(cls.SPECIAL_FUNCS_MAPPER.keys()))}
a "!" (without quote) in front of FUNCTION does the opposite.

Examples:
-m 'col1 = "foo"'
    Rows where the contents of col1 are equal to "foo". Uses string
    comparison.
-m 'col1 = col2'
    Rows where the contents of col1 are equal to the contents of colu2. Uses
    string comparison.
-m 'col1 = 0' or -m 'col1 = 0.0'
    Rows where the numeric contents of col1 are equal to 0. Non numeric values
    will not match.
-m 'col1 != "foo"'
    Rows where the contents of col1 are not equal to "foo". Uses string
    comparison.
-m 'col1 != 0' or -m 'col1 != 0.0'
    Rows where the numeric contents of col1 are not equal to 0. Non numeric
    values will match.
-m 'col1 contains( "foo" )'
    Rows where the contents of col1 contain the string "foo". Uses string
    comparison.
-m 'col1 !contains( "foo" )'
    Rows where the contents of col1 do not contain the string "foo". Uses
    string comparison.
-m 'col1 contains( col2 )'
    Rows where the contents of col1 contain the contents of col2. Uses
    string comparison.
-m 'col1 startswith( "foo" )'
    Rows where the contents of col1 start with the string "foo". Uses
    string comparison.
-m 'col1 endswith( "foo" )'
    Rows where the contents of col1 end with the string "foo". Uses string
    comparison.""")
        sys.exit(0)
        pass

    @classmethod
    def help(cls):
        print(cls.help_text())
        pass

    pass


class CSVHeader:
    """A CSV header row handling class."""

    HEADER_RM_CHARS_RE = re.compile(r'[^A-Za-z_0-9]+')

    def __init__(self, parent: "CSVReadWriteBase", row: list) -> None:
        if not isinstance(parent, CSVReadWriteBase):
            raise CSVException(f"CSVHeader parent must be a subclass of CSVReadWriteBase not a {type(parent).__name__}.")
        if not isinstance(row, list):
            raise CSVException(f"CSVHeader row must be a list, not a {type(parent).__name__}.")
        self._parent = parent
        self._row = None
        self._hdrs2idx = {}
        self._selected_headers = []
        self._selected_idxs = None
        self.set_row(row)
        pass

    def set_row(self, row, warn=True):
        if (self._row is not None or self._hdrs2idx) and warn:
            self._parent.warn(f"Re-setting header row for '{self._parent.filename}'.")
            pass
        self._orig_header_row = row
        tmp_row = [self.HEADER_RM_CHARS_RE.sub('_', x) if isinstance(x, str) else x for x in row]
        self._hdrs2idx = {}
        self._row = []
        for idx, header in enumerate(tmp_row):
            header_name, num = header, -1
            if header is None:
                num = idx
                header = "col"
                header_name = f"col_{self.base26(num)}"
                pass
            while header_name in self._hdrs2idx:
                num += 1
                header_name = f"{header}_{self.base26(num)}"
                pass
            self._row.append(header_name)
            self._hdrs2idx[header_name] = idx
            pass
        if self._parent._debug:
            self._parent.debug(f"In set_row() for {self._parent.filename}: self._hdrs2idx={self._hdrs2idx}")
            self._parent.debug(f"In set_row() for {self._parent.filename}: self._row={self._row}")
            pass
        return self

    @property
    def row(self):
        """Get the row used to create this CSVHeaderRow object."""
        return self._row

    @property
    def selected_headers(self):
        """Get ."""
        # print(f"self._selected_headers={self._selected_headers}")
        return self._selected_headers

    @property
    def hdrs2idx(self):
        """Get hdrs2idx."""
        return self._hdrs2idx

    def get_display_width(self, width=None):
        """Get the width in number or chars of the current display."""
        if width is not None:
            # self.debug(f"get_display_width(): returning provided {width}")
            return width
        if hasattr(self._parent.args, 'display_width') and self._parent.args.display_width is not None:
            # self.debug(f"get_display_width({width}): returning self._parent.args.display_width={self._parent.args.display_width}")
            return self._parent.args.display_width
        try:
            import console
            (width, height) = console.getTerminalSize()
            # self.debug(f"get_display_width(): console.getTerminalSize() returned {width}")
            return width
        except Exception:
            pass
        width = os.popen('tput cols', 'r').read()
        if width:
            # self.debug(f"get_display_width(): returning tput cols = {width}")
            return int(width)
        width = int(os.getenv('COLUMNS', 122))
        # self.debug(f"get_display_width(): returning int(os.getenv('COLUMNS', 122)) = {width}")
        return width

    def get_info_list(self, header_list=None, headers_like=None, show_missing=False):
        """Get the list of strings with idx: header information."""
        header_list = self._row if header_list is None else header_list
        headers_like = headers_like.lower() if headers_like else headers_like
        new_headers, max_idx_width, max_header_width, last_idx = [], 0, 0, None
        for idx, header in enumerate(header_list):
            if headers_like and headers_like not in header:
                continue
            if last_idx is None:
                last_idx = idx
            if show_missing and last_idx is not None and last_idx + 1 != idx:
                new_headers.append("-,-")
                pass
            if self._parent.args.zero_based:
                new_headers.append(f"{idx},{header}")
            else:
                new_headers.append(f"{idx+1},{header}")
                pass
            header_width = len(header)
            if header_width > max_header_width:
                max_header_width = header_width
                pass
            idx_width = len(f"{idx:d}")
            if idx_width > max_idx_width:
                max_idx_width = idx_width
                pass
            pass
        header_list = []
        for header_info in new_headers:
            idx, header = header_info.split(",", 1)
            header_list.append(f"%{max_idx_width}s: %s" % (idx, header))
            pass
        return header_list, max_idx_width, max_header_width

    def get_field_list(self, header_list=None, headers_like=None):
        """Get the list of field numbers for a given set of columns."""
        header_list = self._row if header_list is None else header_list
        headers_like = headers_like.lower() if headers_like else headers_like
        fields = []
        for header in header_list:
            if headers_like and headers_like not in header:
                continue
            idx = self._hdrs2idx[header] if self._parent.args.zero_based else self._hdrs2idx[header] + 1
            fields.append(idx)
        fields = sorted(list(set(fields)))
        idx, last, skipped, new = None, None, False, []
        for idx in fields:
            if last is None:
                last = idx
                # print(f"Added first. Current fields={new}, idx={idx}, last={last}, last_added={last_added}")
                new.append(idx)
                continue
            if idx == last + 1:
                skipped = True
                # print(f"Skipping sequential. Current fields={new}, idx={idx}, last={last}, last_added={last_added}")
                last = idx
                continue
            if skipped:
                seq = f"{new[-1]}-{last}"
                new[-1] = seq
                new.append(idx)
                last = idx
                # print(f"Added sequence {seq}. Current fields={new}, idx={idx}, last={last}, last_added={last_added}")
                skipped = False
                continue
            # print(f"Adding id. Current fields={new}, idx={idx}, last={last}, last_added={last_added}")
            last = idx
            new.append(idx)
            pass
        if fields[-1] not in new:
            # Not sure why I need this...
            new.append(fields[-1])
        return new

    def get_info_text(self, header_list=None, headers_like=None, show_missing=False, in_cols=True, width=None, min_rows=20):
        """Get a list of the header columns."""
        header_info_list, max_idx_width, max_header_width = \
            self.get_info_list(header_list=header_list, headers_like=headers_like, show_missing=show_missing)
        if self._parent.args.no_wrap:
            txt = ""
            for i in header_info_list:
                txt += i + "\n"
                pass
            return txt
        width = self.get_display_width(width)
        if len(header_info_list) < min_rows:
            return "\n".join(header_info_list)
        if not in_cols:
            txt = ""
            for info in header_info_list:
                txt += f"{info}\n"
                pass
            return txt
        header_info_width = max_idx_width + max_header_width + 7
        ncols = int(width / header_info_width)
        nrows = math.ceil(len(header_info_list) / ncols)
        print(f"Width: {width:,}, max_idx_width={max_idx_width}, max_header_width={max_header_width}, header_info_width={header_info_width}, ncols={ncols}, nrows={nrows}")
        nmissing = nrows - (len(header_info_list) % nrows)
        header_info_list = header_info_list + [''] * nmissing
        table = [header_info_list[i:i + nrows] for i in range(0, len(header_info_list), nrows)]
        table = [[row[i] for row in table] for i in range(len(table[0]))]
        fstring = f"%-{header_info_width}s"
        txt = ""
        for row in table:
            txt += ("   ".join([fstring % x for x in row]).rstrip()) + "\n"
            pass
        return txt

    def print(self, headers_like=None, show_missing=False, fh=sys.stdout):
        fh.write(f"Headers from {self._parent.filename}:\n")
        text = self.get_info_text(headers_like=headers_like, show_missing=show_missing)
        if not text.endswith("\n"):
            text += "\n"
            pass
        fh.write(text)
        fh.flush()
        return self

    def hdr2idx(self, header, raise_error=True):
        """Get the index for a given header."""
        # self.debug(f"hdr2idx(): 01 header={header}, raise_error={raise_error}, self._hdrs2idx={self._hdrs2idx}")
        if isinstance(header, int):
            if not getattr(self._parent.args, 'zero_based', False):
                header -= 1
                if header < 0:
                    raise CSVException(f"Specified column '{header + 1}' is not allowed unless using --zero-based")
                pass
            # self.debug(f"hdr2idx(): 02 returning {header }")
            return header
        if header in self._hdrs2idx:
            # self.debug(f"hdr2idx(): 03 returning self._hdrs2idx[{header}] = {self._hdrs2idx[header]}")
            return self._hdrs2idx[header]
        try:
            header = int(header) if getattr(self._parent.args, 'zero_based', False) else int(header) - 1
            if header < 0:
                raise CSVException(f"Specified column '{header + 1}' is not allowed unless using --zero-based")
            # self.debug(f"hdr2idx(): 04 returning {header}")
            return header
        except CSVException as err:
            self._parent.exception(str(err))
            if raise_error:
                return None
            pass
        except ValueError:
            # self.debug(f"hdr2idx(): 05 failed to convert {header} to int.")
            pass
        if raise_error:
            self._parent.exception(
                f"'{self._parent.filename}' has no column / header '{header}'."
            )
            pass
        # self.debug(f"hdr2idx(): 06 Returning None.")
        return None

    def _inc_range(self, start, stop):
        # self.debug(f"_inc_range(): 01 start={start}, stop={stop})")
        if not isinstance(start, int):
            start = self.hdr2idx(start)
            pass
        # self.debug(f"_inc_range(): 02 start={start}, stop={stop})")
        if not isinstance(stop, int):
            stop = self.hdr2idx(stop)
            pass
        # self.debug(f"_inc_range(): 03 start={start}, stop={stop})")
        if start == stop:
            return [start]
        if start < stop:
            return [x for x in range(start, stop + 1)]
        return [x for x in range(start, stop - 1, -1)]

    def _header_range(self, start, stop):
        if not isinstance(start, int):
            start = self.hdr2idx(start)
            pass
        if not isinstance(stop, int):
            stop = self.hdr2idx(stop)
            pass
        if start == stop:
            return [start]
        if start < stop:
            idxs = [x for x in range(start, stop + 1)]
        else:
            idxs = [x for x in range(start, stop - 1, -1)]
            pass
        return [self._row[i] for i in idxs]

    def _headers_to_header_list(self, header_spec, unique=False):  # noqa: C901
        """Convert a string / list / list of strings to a 1-D list of headers."""
        header_list = []
        if isinstance(header_spec, int):
            return [header_spec]
        elif isinstance(header_spec, list):
            for h in header_spec:
                header_list += self.headers_to_header_list(h)
                pass
            return header_list
        elif header_spec in self._hdrs2idx:
            return [header_spec]
        elif "," in header_spec:
            return self._headers_to_header_list(header_spec.split(","))
        elif "-" in header_spec:
            h1, h2 = header_spec.split("-", 1)
            if "-" in h2:
                return self._parent.exception(
                    f"Attempt to get a 'range' from '{header_spec}' "
                    f"which has more than one '-' for '{self._parent.filename}'."
                )
            try:
                return self._header_range(h1, h2)
            except ValueError:
                return self._parent.exception(
                    f"Attempt to get a 'range' from '{header_spec}' but I could not convert"
                    f"one or more of 'h1' or 'h2' for '{self._parent.filename}'."
                )
        elif "*" in header_spec:
            header_re = re.compile(header_spec.replace("*", ".*"))
            return self._headers_to_header_list([x for x in self._row if header_re.match(x)])
            pass
        try:
            return [int(header_spec)]
        except ValueError:
            pass
        self.print()
        if self._parent.args.debug_on:
            # self.debug(f"header_spec={header_spec}")
            # self.debug(f"self._row={self._row}")
            # self.debug(f"self._hdrs2idx={self._hdrs2idx}")
            pass
        # self.fatal(
        raise CSVException(
            f"Attempt to get the index for a non-existent header "
            f"('{header_spec}') for '{self._parent.filename}'."
        )

    def headers_to_header_list(self, header_spec, unique=False):  # noqa: C901
        """Convert a string / list / list of strings to a 1-D list of headers."""
        header_list = self._headers_to_header_list(header_spec)
        if not unique:
            return header_list
        new_list = []
        for h in header_list:
            if h not in new_list:
                new_list.append(h)
                pass
            pass
        return new_list

    def headers_to_indexs(self, header):  # noqa: C901
        """Get the indexes for multiple headers.

        Given one or more headers, ranges or headers, or comma-separated strings
        of headers, return a list of indexes matching those headers.

        "hd1-hd2"
            Return a range of indexes from hd1 to hd2 inclusive and in that order.
            If the index of hd1 is 3 and dh2 is 7, return [3,4,5,6,7]
            If the index of hd1 is 9 and dh2 is 5, return [9,8,7,6,5]
        "hd1,hd9,hd5,hd5"
            Return [idx1, idx9, idx5, idx5]; If the indexes of hd1, hd9, and hd5
            are 1, 9, and 5 respectively, return [1,9,5,5]
        "6"
            Return the index of the column with header "6" if one exists, otherwise
            return [6]
        Etc.
        """
        idxs = []
        if isinstance(header, int):
            return [header]
        elif isinstance(header, list):
            for h in header:
                idxs += self.headers_to_indexs(h)
                pass
            return idxs
        elif header in self._hdrs2idx:
            return [self._hdrs2idx[header]]
        elif "," in header:
            return self.headers_to_indexs(header.split(","))
        elif "-" in header:
            h1, h2 = header.split("-", 1)
            if "-" in h2:
                return self._parent.exception(
                    f"Attempt to get a 'range' from '{header}' "
                    f"which has more than one '-' for '{self._parent.filename}'."
                )
            try:
                # self.debug(f"headers_to_indexs() h1={h1}, h2={h2}")
                return self._inc_range(h1, h2)
            except ValueError:
                return self._parent.exception(
                    f"Attempt to get a 'range' from '{header}' but I could not convert"
                    f"one or more of 'h1' or 'h2' for '{self._parent.filename}'."
                )
        elif "*" in header:
            header_re = re.compile(header.replace("*", ".*"))
            return self.headers_to_indexs([x for x in self._row if header_re.match(x)])
            pass
        try:
            return [int(header)]
        except ValueError:
            pass
        self.print()
        self._parent.fatal(
            f"Attempt to get the index for a non-existent header "
            f"('{header}') for '{self._parent.filename}'."
        )
        pass

    def base26(self, num):
        """Translate a number to aa ab ac format."""
        digits = "abcdefghijklmnopqrstuvwxyz"
        b = len(digits)
        if num == 0:
            return digits[0]
        if num < b:
            return digits[num]
        return self.base26(num // b) + digits[num % b]

    def _unused_header(self, idx, name, first_num=False):
        if first_num:
            num = 0
            header = f"{name}_a"
        else:
            num = -1
            header = f"{name}"
            pass
        while header in self._hdrs2idx:
            num += 1
            header = f"{name}_{self.base26(num)}"
            if num > 100000:
                raise CSVException("Something when seriously wrong. I could not find an unused column name. Please report this bug.")
            pass
        self._hdrs2idx[header] = idx
        pass

    def select_headers(self, headers_spec):
        """Select headers for processing."""
        self._selected_idxs = self.headers_to_indexs(headers_spec)
        if not self._selected_idxs:
            if not self._row:
                raise CSVException("Cannot process a CSV file with no columns.")
            self._selected_idxs = range(len(self._row))
        elif self._parent.has_header_row:
            # Find indexes that don't exist and "fill" the headers out.
            max_selected_idx = max(self._selected_idxs)
            max_idx = len(self._row) - 1
            used_headers = {}
            for header in self._row:
                used_headers[header] = 1
                pass
            if max_selected_idx > max_idx:
                self._row += [None] * (max_selected_idx - max_idx)
                pass
            for idx in range(len(self._row)):
                header = self._row[idx]
                if header is None:
                    header = self._unused_header(idx, "col", first_num=1)
                    self._row[idx] = header
                    pass
                pass
            pass
        self._selected_headers = [self._row[x] for x in self._selected_idxs]
        self._parent.debug(f"self._row={self._row}")
        return self

    def get_cols(self, indexs, row):
        """Get the columns by index from a row."""
        new_row = []
        max_idx = len(row) - 1
        for i in indexs:
            if i > max_idx:
                if self._parent.args.missing_error:
                    raise IndexError(f"Cannot access index {i} for row {row}.")
                new_row.append(None)
            else:
                new_row.append(row[i])
                pass
        return new_row

    def get_selected_cols(self, row):
        """Get the selected columns from a row."""
        if not self._selected_idxs:
            return row
        return self.get_cols(self._selected_idxs, row)

    @property
    def had_header_row(self):
        """Get had_header_row."""
        return self._had_header_row

    pass


class CSVReadWriteBase(ProcInfo):
    """A base class for both reader and writer since they share a lot of stuff."""

    def __init__(self, args, filename, has_header=True, file_progress_bar=None, skip_in=0, skip_out=0, max_in=0, max_out=0, keep_arr=False):
        """Init this class."""
        super().__init__(args, log=False)
        self.set_log_to_file(getattr(self.args, 'do_log', False))
        self._filename = filename
        self._fp = file_progress_bar
        self._fh = None
        self._has_header = has_header
        self._num_rows_in = 0
        self._num_rows_out = 0
        self._finished = False
        self._header = None
        self._skip_in = skip_in
        self._skip_out = skip_out
        self._max_out = max_out
        self._max_in = max_in
        self._keep_empty_in = getattr(self.args, 'keep_empty_in', True)
        self._keep_empty_out = getattr(self.args, 'keep_empty_out', True)
        self._must_match = []
        self._first_row = None
        if keep_arr:
            self._rows_arr = []
        else:
            self._rows_arr = None
            pass
        pass

    @property
    def has_header_row(self):
        """Get if this has a header row."""
        return self._has_header

    def _not_after(self, attr, val, when='start', req_type=None, test_neg=False):
        if when == 'start':
            check_val = self.started
        elif when == 'finish':
            check_val = self.finished
        else:
            raise CSVException(
                f"Coding error: Did not undertand 'when' of value '{when}'. Please report this bug."
            )
        if check_val:
            if self.finished:
                raise CSVException(
                    f"Cannot set {attr} after we have {when}ed processing the file. "
                    f"We have already finished processing all {self.num_rows_in} lines from {self.filename}."
                )
            else:
                raise CSVException(
                    f"Cannot set {attr} after we have {when}ed processing the file. "
                    f"We have already read {self.num_rows_in} lines from {self.filename}."
                )
            pass
        if req_type is not None and not isinstance(val, req_type):
            raise CSVException(
                f"The attribute {attr} must be of type {req_type.__name__}, "
                f"we got a {type(val).__name__} in stead."
            )
        if test_neg and val < 0:
            raise CSVException(
                f"Cannot set {attr} to a negative value ({val}). "
            )
        return val

    @property
    def filename(self):
        """Get the filename."""
        return self._filename

    def set_header(self, row=None):
        """Set the CSVHeader."""
        if self._header is not None:
            raise CSVException("Cannot call set_header() after having already set the header.")
        if row:
            if isinstance(row, CSVHeader):
                self._header = row
            else:
                self._header = CSVHeader(self, row)
                pass
        elif self._has_header:
            first_row = self.get_first_row()
            self._header = CSVHeader(self, first_row)
            pass
        return self._header

    @property
    def header(self):
        """Get the CSVHeader."""
        if self._header is None and self._has_header:
            self._header = self.set_header()
            pass
        return self._header

    @header.setter
    def header(self, val):
        """Set the CSVHeader."""
        self._not_after('header', val, 'start', CSVHeader)
        pass

    @property
    def keep_row_arr(self):
        """Get if we are keeping a copy of the rows as an array for later use."""
        return self._row_arr is not None

    @property
    def started(self):
        """Get if we've started processing alredy."""
        return self._num_rows_in > 0

    @keep_row_arr.setter
    def keep_row_arr(self, val):
        """Set if we are keeping a copy of the rows as an array for later use."""
        if not isinstance(val, bool):
            raise CSVException(f"{val} is not a boolean value.")
        if self.started:
            raise CSVException(f"Cannot set keep_row_arr to {val} after we've already started processing the CSV.")
        if val and self._row_arr is not None:
            raise CSVException(f"Cannot set keep_row_arr to {val} after we've already started keeping the rows.")
        self._row_arr = []
        pass

    @property
    def skip_out(self):
        """Get the number of rows/lines to skip in output. 0 means none."""
        return self._skip_out

    @skip_out.setter
    def skip_out(self, val):
        """Set the number of rows/lines to skip in output. 0 means none."""
        self._not_after('skip_out', val, 'start', int, True)
        pass

    @property
    def skip_in(self):
        """Get the number of rows/lines to skip in input. 0 means none."""
        return self._skip_in

    @skip_in.setter
    def skip_in(self, val):
        """Set the number of rows/lines to skip in input. 0 means none."""
        self._not_after('skip_in', val, 'start', int, True)
        pass

    @property
    def max_in(self):
        """Get the maximum number of rows/lines to process on input. 0 means all."""
        return self._max_in

    @max_in.setter
    def max_in(self, val):
        """Set the maximum number of rows/lines to process on input. 0 means all."""
        self._not_after('max_in', val, 'start', int, True)
        pass

    @property
    def max_out(self):
        """Get the maximum number of rows/lines to return / output. 0 means all."""
        return self._max_out

    @max_out.setter
    def max_out(self, val):
        """Set the maximum number of rows/lines to return / outout. 0 means all."""
        self._not_after('max_out', val, 'start', int, True)
        pass

    @property
    def keep_empty_in(self):
        """Get if we're keeping input lines/rows that are empty."""
        return self._keep_empty_in

    @keep_empty_in.setter
    def keep_empty_in(self, val):
        """Set if we're keeping input lines/rows that are empty."""
        self._not_after_start('keep_empty_in', val, 'start', bool)
        pass

    @property
    def keep_empty_out(self):
        """Get if we're keeping output lines/rows that are empty."""
        return self._keep_empty_out

    @keep_empty_out.setter
    def keep_empty_out(self, val):
        """Set if we're keeping output lines/rows that are empty."""
        self._not_after('keep_empty_out', val, 'start', bool)
        pass

    @property
    def num_rows_in(self):
        """Get num_rows_in."""
        return self._num_rows_in

    @property
    def num_rows_out(self):
        """Get num_rows_out."""
        return self._num_rows_out

    @property
    def finished(self):
        """Get if we've finished processing already."""
        return self._finished

    def _set_stderr_stdin(self):
        if self._file_open_param == 'r':
            self._fh = sys.stdin
            name = "STDIN"
            action = "read from"
        elif self._file_open_param == 'w':
            self._fh = sys.stdout
            name = "STDOUT"
            action = "write to"
        else:
            raise CSVException(
                f"Coding error: self._file_open_param is {self._file_open_param} and I don't understand that."
            )
        if os.path.exists(self.filename):
            raise CSVException(
                f"A file or directory named '{self.filename}' exists. "
                f"I don't know if you want to {action} that or {action} {name}. "
                f"If you want to {action} the a file with name {self.filename}, use the full path. "
                f"If you want to {action} {name}, maybe run from a different directory?"
            )
        if self._fp is not None:
            raise CSVException("Cannot set filehandle to STDIN or STDERR when file_progress_bar is arleady set.")
        self._fp = self._fh
        if self._debug:
            self.debug(f"{action.capitalize()} STDIN")
            pass
        pass

    def _set_fh(self):
        if self._fp is None:
            if self.filename == "-" or self.filename == "STDIN" or self.filename == "STDOUT":
                return self._set_stderr_stdin()
            self._fp = open(self.filename, 'r')
            self._fh = self._fp
            pass
        else:
            self._fh = self._fp.reader_notell()
            pass
        pass

    @property
    def fh(self):
        """Get the file handle."""
        if self._fh is None:
            self._set_fh()
            pass
        return self._fh

    def add_must_match(self, match_spec):
        """Add a criteria that a row must match to be included."""
        if isinstance(match_spec, list):
            for m in match_spec:
                self.add_must_match(m)
                pass
            return self
        self._must_match.append(CSVRowCriteria(self, match_spec, False, self.args.missing_error))
        return self

    def _check_row_ok(self, row):
        if not self._must_match:
            return True
        for m in self._must_match:
            if not m.check(row):
                return False
            pass
        return True

    pass


class CSVWriter(CSVReadWriteBase):
    """A special class of CSV writer."""
    _file_open_param = 'w'

    def __init__(self, args, filename, has_header=True, file_progress_bar=None, skip_in=0, skip_out=0, max_in=0, max_out=0, keep_arr=False):
        super().__init__(args, filename, has_header, file_progress_bar, skip_in, skip_out, max_in, max_out, keep_arr)
        self._writer = None
        self._remaining_skip_out = self.args.skip_output_rows
        pass

    def writerow(self, row):
        if self._remaining_skip_out > 0:
            self._remaining_skip_out -= 1
            return True
        if self._writer is None:
            self._writer = csv.writer(self.fh)
            pass
        if self.args.max_output_rows > 0:
            if self._num_rows_out >= self.args.max_output_rows:
                return False
            pass
        if not self._num_rows_out and self._has_header:
            self._writer.writerow(self._header.row)
            pass
        self._num_rows_out += 1
        if not self.args.keep_empty_out:
            has = False
            for x in row:
                if x is not None or x != "":
                    has = True
                    break
                pass
            if not has:
                return True
            pass
        self._writer.writerow(row)
        return True

    pass


class CSVReader(CSVReadWriteBase):
    """A special class of CSV reader."""
    _file_open_param = 'r'

    def __init__(self, args, filename, has_header=True, file_progress_bar=None, skip_in=0, skip_out=0, max_in=0, max_out=0, keep_arr=False):
        super().__init__(args, filename, has_header, file_progress_bar, skip_in, skip_out, max_in, max_out, keep_arr)
        self._csv_reader_obj = None
        self._remaining_skip_in = self._skip_in
        pass

    @property
    def csv_reader_obj(self):
        """Get the csv.reader object."""
        if not self._csv_reader_obj:
            self._csv_reader_obj = csv.reader(self.fh)
            pass
        return self._csv_reader_obj

    @property
    def csv_reader_obj_iterator(self):
        """Get the csv.reader object line iterator that is wrapped by the FileProgressBar class."""
        if not self._csv_reader_obj:
            self._csv_reader_obj = csv.reader(self.fh)
            pass
        return self._csv_reader_obj

    def get_first_row(self):
        if self._first_row is not None:
            return self._first_row
        for row in self.csv_reader_obj:
            # If we're supposed to skip lines/rows, do so before we do anything
            # else.
            while self._remaining_skip_in > 0:
                row = next(self._csv_reader_obj)
                self._remaining_skip_in -= 1
                pass
            if not row and not self._keep_empty_in:
                continue
            self._first_row = row
            break
        return self._first_row

    @property  # noqa C901
    def rows(self):
        """Get a generic read or write row iterator that does not load all the data first."""
        # print()
        # print()
        # print()
        # self.info(f"self._fh.__class__ = {self._fh.__class__}")
        # print()
        # print()
        # print()
        # If we've already finished loading / processing this CSV, then
        if self._finished:
            # If we did not "save" the rows, there is nothing we can do.
            if self._rows_arr is None:
                raise CSVException(f"Can only iterate over the rows of '{self.filename}' once. Close and re-open to do it again.")
            # If we saved the rows, we can iterate over them again!
            for row in self._rows_arr:
                yield row
                pass
            return None
        # Make sure we have header info if we have not gotten it already.
        # TODO: Check to make sure this is needed.
        if self._has_header and self._first_row is None:
            self.set_header()
            pass
        try:
            for row in self.csv_reader_obj:
                # If we're skipping empty input rows, skip this.
                if not row and not self._keep_empty_in:
                    continue
                # Count this input row
                self._num_rows_in += 1
                # If we've hit the max number of input rows, terminate
                # the iteration.
                if self._max_in > 0 and self._num_rows_in > self._max_in:
                    break
                # Is this row OK to count?
                if not self._check_row_ok(row):
                    continue
                # If the row is not empty OR we keep empty rows, count it and
                # "return" it during the iteration.
                if row or self._keep_empty_out:
                    # Continue skipping input lines if we're supposed to
                    if self._remaining_skip_in > 0:
                        self._remaining_skip_in -= 1
                        continue
                    self._num_rows_out += 1
                    # If we've hit the max number of rows to output, stop
                    if self._max_out > 0 and self._num_rows_out > self._max_out:
                        break
                    # TODO: Should create the columns needed here.

                    # Make the row contain only the selected columns, but only if
                    # this is not the header row, since we can't select columns
                    # until we have the header row (if any).
                    row = self.header.get_selected_cols(row)
                    # If self._rows_arr is not None it means we shold "save' the
                    # rows for possible later iteration
                    if self._rows_arr is not None:
                        self._rows_arr.append(row)
                        pass
                    yield row
                    pass
                pass
            pass
        except Exception as e:
            self.err(f"\n\nAn error occured reading line number {self._num_rows_in + 1:,d} from {self.filename}.\n\n")
            raise e
        # Mark processing as finished
        self._finished = True
        self.fh.close()
        return None

    pass


class CSVProcessor(ProcInfo):
    """A convenience class for dealing with CSV files / data."""

    _parser = None
    _info_map = None
    _common_args = None

    def __init__(self, args, filenames, has_header_row=True, file_progress_bar=False):
        """Init this object."""
        super().__init__(args, log=getattr(args, 'do_log', False))
        self._current_reader = None
        self._mf = None
        if isinstance(filenames, str):
            filenames = [filenames]
        elif not isinstance(filenames, list):
            raise ValueError(f"{filenames} is neither a string nor a list.")
        self._files = filenames
        self._fpbs = [None for x in self._files]
        if file_progress_bar is True:
            self._mf = MultiFileProgress(filenames, self).start()
            self._files = self._mf.files
            self._fpbs = self._mf.file_progress_bars
            pass
        elif isinstance(file_progress_bar, FileProgressBar):
            if len(filenames) > 1:
                raise ValueError(
                    f"FileProgressBar only works with one file, but {len(filenames)} were provided. "
                    f"Maybe use a MultiFileProgress in stead?"
                )
            self._fpbs = [file_progress_bar]
            pass
        elif file_progress_bar is not False:
            raise ValueError(f"file_progress_bar must be one of True, False or a FileProgressBar() object, not {file_progress_bar}.")
        self._readers = []
        for idx, filename in enumerate(self._files):
            fpb = self._fpbs[idx]
            reader = CSVReader(self.args, filename, has_header=has_header_row, file_progress_bar=fpb)
            if getattr(self.args, 'selected_columns', []):
                reader.header.select_headers(self.args.columns)
                pass
            self._readers.append(reader)
            pass
        pass

    @property
    def readers(self):
        """Get a readers iterator."""
        for reader in self._readers:
            yield reader
            pass
        pass

    def select_headers(self, header_spec):
        """Select specific headers."""
        for reader in self._readers:
            reader.header.select_headers(header_spec)
            pass
        return self

    def set_output(self, filename, header_spec):
        """Set the output for procesing."""
        self._writer = CSVWriter(
            self.args,
            filename,
            has_header=getattr(self.args, 'output_header', True),
            file_progress_bar=None,
            skip_in=0,
            skip_out=getattr(self.args, 'skip_output_rows', 0),
            max_in=getattr(self.args, 'max_input_rows', 0),
            max_out=0,
            keep_arr=False,
        )
        # print(self._writer)
        row = self._readers[0].header.selected_headers
        header = CSVHeader(self._writer, row)
        self._writer.set_header(header)
        return self

    @property
    def current_reader(self):
        """Get current reader."""
        return self._current_reader

    @property
    def current_header(self):
        """Get the header for the currently active reader."""
        return self.current_reader.header

    @property
    def rows(self):
        """Get row iterator across all CSV readers."""
        for reader in self.readers:
            self._current_reader = reader
            for row in reader.rows:
                yield row
                pass
            pass
        pass

    def process(self):
        """Process all rows."""
        for row in self.rows:
            if self._writer.writerow(row) is False:
                break
            pass
        pass

    def add_must_match(self, match_spec):
        """Add a must match criteria."""
        for reader in self._readers:
            reader.add_must_match(match_spec)
            pass
        return self

    @staticmethod
    def help_create():
        """Print help about creaing a new column."""
        print("""Generally:
Examples:
-C 'new_col = col_1 OPER col_2'

     OPER is the Pythonic operator: one of the following:

    + Addition, - Subtraction, / Divistion, * Multiplication,
    ** Raising to the power, | Bitwise OR, & Bitwise AND, << Bitwise left shift
    >> Bitwise right shift, ~ Bitwise component, ^ Bitwise XOR

    A new column named new_col is populated with the result of OPER. If the
    values in col_1 and col_2 are converted to numbers (either floats or ints)
    and the resulting value is stored in new_col. If a value cannot be converted
    to a number, zero is used instead. NOTE: This can result in np.nan values.

    NOTE: If col_1 does not map on to a column header, we try to convert it into
    a numeric literal. It will not be "converted" into a column index.

-T 'new_col = col_1 + col_2'

   Similar to the -C, but no numeric converstions take place. Everything is
   treated as a string. Therefore, 'new_col=col_1+col_2' creates a new column
   named 'new_col' which contains the values of col_1 and col_2 concatenated
   together.
""")
        sys.exit(0)
        pass

    @classmethod
    def get_argprase(cls, parser: argparse.ArgumentParser = None, files: bool = False, prog: str = None) -> argparse.ArgumentParser:
        """Add common default arguments."""
        if cls._parser is not None:
            return cls._parser
        if prog is None:
            prog = ProcInfo.MAIN_BASENAME
            pass
        if parser is None:
            parser = argparse.ArgumentParser(
                prog=prog,
                description='A csvutils based script.',
            )
            pass
        if files:
            parser.add_argument('files', default=[], nargs='+', help="Files to process. If this is a directory, process all files in the directory.")  # noqa: E501
            pass
        parser.add_argument('--debug', default=False, action='store_true', dest='debug_on', help="Turn debugging on.")  # noqa: E501
        parser.add_argument('--run-self-tests', default=False, action='store_true', dest='run_self_tests', help="Run self-tests, if any.")  # noqa: E501
        parser.add_argument('-C', '--for-cut', default=False, action='store_true', dest='for_cut', help="Output field numbers for cut. WARNING: 'cut' does not handle fields out of order.")  # noqa: E501
        parser.add_argument('-H', '--show-headers', default=False, action='store_true', dest='show_headers', help="Show the CSV headers and exit.")  # noqa: E501
        parser.add_argument('-HL', '--show-headers-like', default=False, dest='headers_like', metavar='STRING', help="Show the CSV headers that contain STRING (case insensitive).")  # noqa: E501
        parser.add_argument('-W', '--no-wrap', default=False, dest='no_wrap', action='store_true', help="Do not attempt to wrap column info for --show-headers or --show-headers-like, just print one per line.")  # noqa: E501
        parser.add_argument('-Z', '--zero-based', default=False, action='store_true', dest='zero_based', help="Use zero-based indexing.")  # noqa: E501
        parser.add_argument('-c', '--columns', default=[], action='append', dest='input_columns', metavar='SPEC', help="The columns to output from the CSV. For example, if a CSV file has columns a,b,c,d, you can specify -c 'a-c,b,d-a' (which is the same as -c '1-3,2,4-1' or -c '0-2,1,3-0' if --zero-based is provided) and the output columns will be a,b,c,b,d,c,b,a. Note that a range may be reversed and columns may be repeated.")  # noqa: E501
        parser.add_argument('-cr', '--create-column', default=[], action='append', dest='created_columns', metavar='SPEC', help="Create a mew column based on the specification SPEC (try -i create).")  # noqa: E501
        parser.add_argument('-hf', '--header-file', default=None, dest='header_file', metavar='FILE', help="Use the first line in FILE for the column header names.")  # noqa: E501
        parser.add_argument('-dw', '--display-width', default=None, dest='display_width', type=int, help="Specify the width (in number of characters) of the screen. Used to display information. I'll do my best to guess using the $COLUMNS environment variable.")  # noqa: E501
        parser.add_argument('-i', '--info', choices=sorted(cls._info_map.keys()), dest="info", help='Get additional information on an argument or command.')
        parser.add_argument('-m', '--must-match', default=[], action='append', dest='must_match', metavar='SPEC', help="Include only rows that match the criteria specified in SPEC (try -i match).")  # noqa: E501
        parser.add_argument('-mir', '--max-input-rows', default=0, dest='max_input_rows', type=int, metavar='INT', help="Stop processing after this number of rows while reading input.")  # noqa: E501
        parser.add_argument('-mor', '--max-output-rows', default=0, dest='max_output_rows', type=int, metavar='INT', help="Stop processing after this number of rows while reading output.")  # noqa: E501
        parser.add_argument('-o', '--output-file', default="STDOUT", dest='output_file', metavar='FILE', help="Save to this output file. If this is '-' or none is provided, output to STDOUT.")  # noqa: E501
        parser.add_argument('-q', '--quiet', default=0, dest='quiet', action='count', help="Decrease verbosity. Can have multiple.")  # noqa: E501
        parser.add_argument('-sir', '--skip-input-rows', default=0, dest='skip_input_rows', type=int, metavar='INT', help="Skip these number of rows while reading input. Useful if the header row and data do not start on the first line")  # noqa: E501
        parser.add_argument('-sor', '--skip-ouptut-rows', default=0, dest='skip_output_rows', type=int, metavar='INT', help="Skip these number of ouptut rows.")  # noqa: E501
        parser.add_argument('-v', '--verbose', default=0, dest='verbosity', action='count', help="Increase verbosity. Can have multiple.")  # noqa: E501
        ProcInfo.set_argparse_parser(parser)
        tog = ProcInfo.toggler
        tog(['-missing-error'], "Raise an error if a column data is missing.", False, 'missing_error')  # noqa: E501
        tog(['-log'], "Log information to a log file.", False, 'do_log')  # noqa: E501
        tog(['-inline'], "Output immediately.", True, 'output_inline')  # noqa: E501
        tog(['-show-skipped'], "show skipped indexes shen using -L.", False, 'show_skipped_headers')  # noqa: E501
        tog(['kei', '--keep-empty-input'], "Keep empty rows read from input.", True, 'keep_empty_in')  # noqa: E501
        tog(['keo', '--keep-empty-output'], "Keep empty rows in output.", True, 'keep_empty_out')  # noqa: E501
        cls._parser = parser
        return cls._parser

    @classmethod
    def parse_args(cls, parser: argparse.ArgumentParser = None):
        """Run pase_args on the parser (use default parser if none provided)."""
        if parser is None:
            if cls._parser is None:
                cls.get_argprase(files=True)
                pass
            parser = cls._parser
            pass
        if cls._common_args is not None:
            raise ValueError(f"{cls.__name__}.parse_args() should not be called after "
                             f"{cls.__name__}._common_args has already been set. "
                             f"Did you call it more than once?")
        args = parser.parse_args()
        args.verbosity = 1 + args.verbosity - args.quiet
        if hasattr(args, 'info') and args.info in cls._info_map:
            cls._info_map[args.info]()
            pass
        return args

    @classmethod
    def main(cls):
        """Do the main event."""
        args = CSVProcessor.parse_args()
        args.selected_columns = getattr(args, 'columns', [])
        c = CSVProcessor(args, args.files, has_header_row=True)
        if getattr(args, 'run_self_tests', False):
            return cls.run_self_tests()
        if args.show_headers or args.headers_like:
            for reader in c._readers:
                reader.header.print(args.headers_like, args.show_skipped_headers)
                pass
            sys.exit(0)
            pass
        c.add_must_match(args.must_match).select_headers(args.input_columns)
        if args.for_cut:
            for reader in c._readers:
                h = reader.header
                fields = h.get_field_list(h.selected_headers, args.headers_like)
                fields = ",".join([str(x) for x in fields])
                print(f"cut -d, -f {fields}")
                pass
            sys.exit(0)
            pass
        c.set_output(args.output_file, args.input_columns).process()
        pass
    pass


# Put here because syntax checkers have a problem with it being defiend inside the class.
CSVProcessor._info_map = {
    "create": CSVProcessor.help_create,
    "match": CSVRowCriteria.help,
}


if __name__ == "__main__":
    CSVProcessor.main()
    sys.exit(0)
    pass
