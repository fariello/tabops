#!/usr/bin/env python3
"""A convenience CSV handler"""
import csv
import sys
import argparse

from general.procs import ProcInfo
from general.fileprogress import FileProgressBar


class CSVFileHandler(ProcInfo):
    """A convenience calss for dealing with CSV files / data."""

    def __init__(self, args, filename, has_header_row=True, fileprog=None):
        super().__init__(args, log=False)
        self.set_log_to_file(self.get_arg('do_log', False))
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
        pass

    @property
    def data(self):
        if not self._loaded:
            self.load()
            pass
        return self._data

    def set_has_header_row(self, value):
        self._has_header_row = bool(value)
        return self

    def set_fileprogressbar(self, fileprog):
        if not isinstance(fileprog, FileProgressBar):
            raise ValueError(f"'fileprog' (of type {type(fileprog).__name__} is not a FileProgressBar.")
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
    def fh(self):
        if self._fh is None:
            if self._fp is None:
                # self._fp = FileProgressBar(self.filename, self)
                self._fp = open(self.filename,'r')
                self._fh = self._fp
            else:
                self._fh = self._fp.reader_notell()
                pass
            pass
        return self._fh

    def load(self):
        """Load the data form the file."""
        if self._loaded:
            return self
        if self._data is None:
            self._data = []
            pass
        self._load_header_row()
        for row in self.csv_reader:
            self._data.append(self.get_selected_cols(row))
            pass
        self._loaded = True
        return self

    def show_headers(self):
        print("Headers:")
        for header in self._header_row:
            print(f"{self._hdrs2idx[header]:3d}: {header}")
            pass
        pass

    def set_header_row(self, row, warn=True):
        if (self._header_row is not None or self._hdrs2idx) and warn:
            self.warn(f"Re-setting header row for CSVFileHandler('{self.filename}').")
        self._header_row = row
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

    def hdr2idx(self, header):
        """Get the index for a given header."""
        if header in self._hdrs2idx:
            return self._hdrs2idx[header]
        raise ValueError(f"Attempt to get the index for a non-existent header "
                         f"('{header}') for CSVFileHandler('{self.filename}').")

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

    def hdr2idxs(self, header):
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
        if isinstance(header, list):
            for h in header:
                idxs += self.hdr2idxs(h)
                pass
            return idxs
        if header in self._hdrs2idx:
            return [self._hdrs2idx[header]]
        if "-" in header:
            h1, h2 = header.split("-", 1)
            if "-" in h2:
                raise ValueError(
                    f"Attempt to get a 'range' from '{header}' "
                    f"which has more than one '-' for CSVFileHandler('{self.filename}')."
                )
            try:
                return self._inc_range(h1, h2)
            except ValueError:
                raise ValueError(
                    f"Attempt to get a 'range' from '{header}' but I could not convert"
                    f"one or more of 'h1' or 'h2' for CSVFileHandler('{self.filename}')."
                )
            pass
        if "," in header:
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
        pass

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
        parser.add_argument('-c', '--columns', default=[], action='append', dest='columns', help="The columns to use from the CSV.")  # noqa: E501
        parser.add_argument('-H', '--headers', default=False, action='store_true', dest='show_headers', help="Show the CSV headers and exit.")  # noqa: E501
        parser.add_argument('-d', '--debug', default=False, action='store_true', dest='debug_on', help="Turn debugging on.")  # noqa: E501
        parser.add_argument('-q', '--quiet', default=0, dest='quiet', action='count', help="Decrease verbosity. Can have multiple.")  # noqa: E501
        parser.add_argument('-v', '--verbose', default=0, dest='verbosity', action='count', help="Increase verbosity. Can have multiple.")  # noqa: E501
        tog(['-log'], "Log information to a log file.", False, 'do_log')  # noqa: E501
        args = parser.parse_args()
        args.verbosity = 1 + args.verbosity - args.quiet
        for filename in args.files:
            c = CSVFileHandler(args, filename).select_headers(args.columns)
            if args.show_headers:
                c.show_headers()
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
