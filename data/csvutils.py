#!/usr/bin/env python3
"""A convenience CSV handler"""
import csv
import sys
import argparse
import re
import os
import math

from general.procs import ProcInfo
from general.fileprogress import FileProgressBar


class CSVCriteriaParseException(ValueError):
    pass


class CSVCriteria:

    SPECIAL_CHARS = ['~', '=', '<', '>', '!']
    SPECIAL_FUNCS_MAPPER = {
        "startswith": "startswith", "starts": "startswith", "endswith": "endswith",
        "ends": "endswith", "cont": "contains", "contains": "contains",
    }
    SPECIAL_RE = re.compile('.*[' + ''.join(SPECIAL_CHARS) + '].*')
    SPECIAL_FUNCS_RE_STR = '(' + '|'.join(SPECIAL_FUNCS_MAPPER.keys()) + ')'
    QUOTED_RE = re.compile(r'^\s*(["\'])([^\1]+?)\1\s*(.*)$')
    UNQUOTED_RE = re.compile(r'^\s*(.*?)\s*([~=<>!].*|[^~=<>!]*)$')
    CONDITION_SYMBOL_RE = re.compile(r'^\s*([^~=<>!]+|)(==|=|!=|<|>|<=|=>|~=|~!)\s*(.*)$')
    CONDITION_LONG_RE = re.compile(r'^\s*(!?)\s*' + SPECIAL_FUNCS_RE_STR + r'\s*(\()\s*(.*?)\s*(\))\s*')
    raise_exceptions = False

    def exception(self, msg):
        if self.raise_exceptions:
            raise CSVCriteriaParseException(msg)
        return self._parent.fatal(msg)

    def __init__(self, parent, criteria, negate):
        self._condition = None
        self._criteria = criteria
        self._first_val_is_idx = None
        self._first_part = None
        self._first_quoted = None
        self._first_val = None
        self._function = None
        self._negate = negate
        self._parent = parent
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
        idx = self._parent.hdr2idx(what, False)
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
                print(f" Matched QUOTED_RE r'{self.QUOTED_RE.pattern}': input=\"{rest}\"; Return: quoted={quoted}, match=\"{first}\", rest=\"{rest}\"")
                pass
            return quoted, first, rest
        if self._debug:
            print(f" NO Match QUOTED_RE r'{self.QUOTED_RE.pattern}': input=\"{rest}\"")
            pass
        if not self.SPECIAL_RE.match(rest):
            if self._debug:
                print(f" NO Match SPECIAL_RE r'{self.SPECIAL_RE.pattern}': input=\"{rest}\"; Return: quoted=False, match=\"{rest}\", rest=\"\"")
                pass
            return False, rest, ""
        if self._debug:
            print(f" Match SPECIAL_RE r'{self.SPECIAL_RE.pattern}'")
            pass
        m = self.UNQUOTED_RE.search(rest)
        if m:
            first, rest = m.group(1), m.group(2)
            if self._debug:
                print(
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
            print(
                f"CSVCriteria('{self._criteria}') - Must{' NOT' if self._negate else ''} Match:\n"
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
            print(f"After self._parse_next({self._rest})")
            pass
        self._first_quoted, self._first_part, self._rest = self._parse_next(self._rest)
        self._pinfo()
        if self._debug:
            print(f"After self._parse_condition({self._rest})")
            pass
        self._negate, self._condition, self._rest = self._parse_condition(self._rest)
        self._pinfo()
        if self._debug:
            print(f"After self._parse_next({self._rest})")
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

    def check(self, row):
        if self._debug:
            # print(f"Checking {row}.")
            pass
        a = row[self._first_val] if self._first_val_is_idx else self._first_val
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
        b = row[self._second_val] if self._second_val_is_idx else self._second_val
        if self._debug:
            print(f"Checking a={type(a).__name__}({a}), b={type(b).__name__}({b}), condition={self._condition}, is_num={self._is_num}.")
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


class CSVFileHandler(ProcInfo):
    """A convenience calss for dealing with CSV files / data."""

    HEADER_RM_CHARS_RE = re.compile(r'[^A-Za-z_ ]+')

    def __init__(self, args, filename, has_header_row=True, fileprog=None):
        """Init this object."""
        super().__init__(args, log=False)
        self.set_log_to_file(getattr(self.args, 'do_log', False))
        self._filename = filename
        self._has_header_row = has_header_row
        self._rows_read = 0
        self._header_row = None
        self._hdrs2idx = {}
        self._selected_idxs = None
        self._fp = fileprog
        self._fh = None
        self._started = False
        self._loaded = False
        self._data = None
        self._reader = None
        self._csv_writer = None
        self._output_inline = getattr(self.args, 'output_inline', True)
        self._must_match = []
        # self._must_not_match = []
        pass

    @property
    def hdrs2idx(self):
        """Get hdrs2idx."""
        return self._hdrs2idx

    @property
    def header_row(self):
        """Get header_row."""
        return self._header_row

    @property
    def data(self):
        """Get the data."""
        if not self._loaded:
            self.load()
            pass
        return self._data

    def add_must_match(self, criteria):
        self._must_match.append(CSVCriteria(self, criteria, False))
        pass

    # def add_must_not_match(self, criteria):
    #     self._must_match.append(CSVCriteria(self, criteria, True))
    #     pass

    def set_has_header_row(self, value):
        self._has_header_row = bool(value)
        return self

    def set_fileprogressbar(self, fileprog):
        if not isinstance(fileprog, FileProgressBar):
            return self.exception(f"'fileprog' (of type {type(fileprog).__name__} is not a FileProgressBar.")
        self._fp = fileprog
        return self

    def _load_header_row(self):
        if not self._has_header_row or self._header_row:
            return self
        self.set_header_row(next(self.csv_reader))
        return self

    @property
    def csv_reader(self):
        if not self._reader:
            self._reader = csv.reader(self.fh)
            pass
        return self._reader

    @property
    def csv_writer(self):
        if not self._csv_writer:
            self._csv_writer = csv.writer(sys.stdout)
            pass
        return self._csv_writer

    @property
    def fh(self):
        if self._fh is None:
            if self._fp is None:
                # self._fp = FileProgressBar(self.filename, self)
                self._fp = open(self.filename, 'r')
                self._fh = self._fp
            else:
                self._fh = self._fp.reader_notell()
                pass
            pass
        return self._fh

    def _handle_input_row(self, row, is_header=False):
        if self._must_match and not is_header:
            for m in self._must_match:
                if not m.check(row):
                    return
                pass
            pass
        if self._csv_writer:
            try:
                self._csv_writer.writerow(self.get_selected_cols(row))
            except BrokenPipeError:
                sys.exit(1)
                pass
            pass
        else:
            self._data.append(self.get_selected_cols(row))
            pass
        pass

    def load(self):
        """Load the data form the file."""
        if self._loaded:
            return self
        if self._data is None:
            self._data = []
            pass
        self._load_header_row()
        _ = self.csv_writer if self._output_inline else None
        self._handle_input_row(self._header_row, is_header=True)
        for row in self.csv_reader:
            self._handle_input_row(row)
            pass
        self._loaded = True
        return self

    def _chunk_list(self, l, n):
        # looping till length l
        for i in range(0, len(l), n):
            yield l[i:i + n] 

    def _header_cols(self, header_list):
        width = int(os.getenv('COLUMNS', 122))
        max_len = None
        for line in header_list:
            if max_len is None or len(line) > max_len:
                max_len = len(line)
                pass
            pass
        num_cols = int(width / (max_len + 6))
        num_rows = math.ceil(len(header_list) / num_cols)
        header_list = list(self._chunk_list(header_list, num_rows))
        output = []
        for col, col_list in enumerate(header_list):
            for row, header in enumerate(col_list):
                if not col:
                    output.append(["" for x in range(len(header_list))])
                    pass
                try:
                    output[row][col] = header
                except IndexError as err:
                    for col_idx, col_list in enumerate(header_list):
                        print(f"col{col_idx}={col_list}")
                        pass
                    print(f"ERR: output={output}")
                    print(f"ERR: row={row}, col={col}")
                    raise err
                pass
            pass
        fstring = f"%-{max_len}s"
        for row in output:
            print(" ".join([fstring % x for x in row]).rstrip())
            pass
        return self

    def show_headers(self, headers_like=None, show_missing=False):
        headers_like = headers_like.lower() if headers_like else headers_like
        print("Headers:")
        last = None
        header_list = []
        for idx, header in enumerate(self._header_row):
            if headers_like and headers_like not in header:
                continue
            if last is not None and idx > last + 1 and show_missing:
                header_list.append("  - : -")
                pass
            header_list.append(f"{idx:4d}:{header}")
            last = idx
            pass
        if len(header_list) > 20:
            return self._header_cols(header_list)
        else:
            for line in header_list:
                print(line)
                pass
            pass
        return self

    def set_header_row(self, row, warn=True):
        if (self._header_row is not None or self._hdrs2idx) and warn:
            self.warn(f"Re-setting header row for CSVFileHandler('{self.filename}').")
            pass
        self._orig_header_row = row
        self._header_row = [self.HEADER_RM_CHARS_RE.sub('_', x) for x in row]
        self._hdrs2idx = {}
        if self._has_header_row:
            for idx, header in enumerate(self._header_row):
                header_name, num = header, 0
                while header_name in self._hdrs2idx:
                    num += 1
                    header_name = f"{header}_{num}"
                    pass
                self._hdrs2idx[header_name] = idx
                pass
            pass
        return self

    def hdr2idx(self, header, raise_error=True):
        """Get the index for a given header."""
        if isinstance(header, int):
            return header
        if header in self._hdrs2idx:
            return self._hdrs2idx[header]
        try:
            return int(header)
        except ValueError:
            pass
        if raise_error:
            return self.exception(
                f"Attempt to get the index for a non-existent header "
                f"('{header}') for CSVFileHandler('{self.filename}')."
            )
        return None

    def _inc_range(self, start, stop):
        if not isinstance(start, int):
            start = self.hdr2idx(start)
            pass
        if not isinstance(stop, int):
            stop = self.hdr2idx(stop)
            pass
        if start == stop:
            return [start]
        if start < stop:
            return [x for x in range(start, stop + 1)]
        return [x for x in range(start, stop - 1, -1)]

    def hdr2idxs(self, header):  # noqa: C901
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
                idxs += self.hdr2idxs(h)
                pass
            return idxs
        elif header in self._hdrs2idx:
            return [self._hdrs2idx[header]]
        elif "-" in header:
            h1, h2 = header.split("-", 1)
            if "-" in h2:
                return self.exception(
                    f"Attempt to get a 'range' from '{header}' "
                    f"which has more than one '-' for CSVFileHandler('{self.filename}')."
                )
            try:
                return self._inc_range(h1, h2)
            except ValueError:
                return self.exception(
                    f"Attempt to get a 'range' from '{header}' but I could not convert"
                    f"one or more of 'h1' or 'h2' for CSVFileHandler('{self.filename}')."
                )
            pass
        elif "," in header:
            return self.hdr2idxs(header.split(","))
        try:
            return [int(header)]
        except ValueError:
            pass
        self.show_headers()
        self.fatal(
            f"Attempt to get the index for a non-existent header "
            f"('{header}') for CSVFileHandler('{self.filename}')."
        )

    def load_header_row(self):
        """Load the header row from the CSV file."""
        if not self._header_row:
            self._load_header_row()
        return self

    def select_headers(self, headers_spec):
        """Select headers for processing."""
        self._load_header_row()
        self._selected_idxs = self.hdr2idxs(headers_spec)
        return self

    def get_cols(self, indexs, row):
        """Get the columns by index from a row."""
        return [row[i] for i in indexs]

    def get_selected_cols(self, row):
        """Get the selected columns from a row."""
        if not self._selected_idxs:
            return row
        return self.get_cols(self._selected_idxs, row)

    @property
    def had_header_row(self):
        """Get had_header_row."""
        return self._had_header_row

    @property
    def filename(self):
        """Get the filename."""
        return self._filename

    @staticmethod
    def help_criteria():
        print(f"""Generally:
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
FUNCTION is one of {', '.join(sorted(CSVCriteria.SPECIAL_FUNCS_MAPPER.keys()))}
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

    @staticmethod
    def help_create():
        print(f"""Generally:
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

    @staticmethod
    def main():
        """Do the main event."""
        parser = argparse.ArgumentParser(
            prog=ProcInfo.MAIN_BASENAME,
            description='A simpe CSV reader for testing.',
            # formatter_class=argparse.ArgumentDefaultsHelpFormatter,
        )
        ProcInfo.set_argparse_parser(parser)
        tog = ProcInfo.toggler
        parser.add_argument('files', default=[], nargs='+', help="Files to process. If this is a directory, process all files in the directory.")  # noqa: E501
        parser.add_argument('--debug', default=False, action='store_true', dest='debug_on', help="Turn debugging on.")  # noqa: E501
        parser.add_argument('-H', '--headers', default=False, action='store_true', dest='show_headers', help="Show the CSV headers and exit.")  # noqa: E501
        parser.add_argument('-L', '--headers-like', default=False, dest='headers_like', help="Show the CSV headers that contain the string (case insensitive).")  # noqa: E501
        # parser.add_argument('-M', '--must-not-match', default=[], action='append', dest='must_not_match', help="Exclude any rows that match the provided criteria (see --help-crit).")  # noqa: E501
        parser.add_argument('-T', '--run-tests', default=False, action='store_true', dest='run_tests', help="Run tests.")  # noqa: E501
        parser.add_argument('-c', '--columns', default=[], action='append', dest='columns', help="The columns to use from the CSV.")  # noqa: E501
        parser.add_argument('-C', '--create', default=[], action='append', dest='created_columns', help="Create a mew column based on the specification (see --help-create).")  # noqa: E501
        parser.add_argument('-t', '--create-text', default=[], action='append', dest='created_text_columns', help="Create a mew column text based on the specification (see --help-create).")  # noqa: E501
        parser.add_argument('-m', '--must-match', default=[], action='append', dest='must_match', help="Include only rows that match the provided criteria (see --help-crit).")  # noqa: E501
        parser.add_argument('--help-crit', default=False, action='store_true', dest='help_criteria', help="Show the CSV headers and exit.")  # noqa: E501
        parser.add_argument('--help-create', default=False, action='store_true', dest='help_create', help="Show the CSV headers and exit.")  # noqa: E501
        parser.add_argument('-q', '--quiet', default=0, dest='quiet', action='count', help="Decrease verbosity. Can have multiple.")  # noqa: E501
        parser.add_argument('-v', '--verbose', default=0, dest='verbosity', action='count', help="Increase verbosity. Can have multiple.")  # noqa: E501
        tog(['-log'], "Log information to a log file.", False, 'do_log')  # noqa: E501
        tog(['-inline'], "Output immediately.", True, 'output_inline')  # noqa: E501
        tog(['-show-skipped'], "show skipped indexes shen using -L.", False, 'show_skipped_headers')  # noqa: E501
        args = parser.parse_args()
        args.verbosity = 1 + args.verbosity - args.quiet
        if args.help_criteria:
            CSVCriteria.help_criteria()
            pass
        if args.help_create:
            CSVCreate.help_create()
            pass
        if args.run_tests:
            CSVCriteria.raise_exceptions = True
        for filename in args.files:
            c = CSVFileHandler(args, filename).select_headers(args.columns)
            for criteria in args.must_match:
                c.add_must_match(criteria)
                pass
            # for criteria in args.must_not_match:
            #     c.add_must_not_match(criteria)
            #     pass
            if args.show_headers or args.headers_like:
                c.show_headers(args.headers_like, args.show_skipped_headers)
            else:
                c.load()
                writer = csv.writer(sys.stdout)
                for row in c.data:
                    writer.writerow(row)
                    pass
                pass
            pass
        pass


if __name__ == "__main__":
    CSVFileHandler.main()
    sys.exit(0)
    pass
