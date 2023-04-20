#!/usr/bin/env python3
import random
import argparse


def get_val(spec):
    if spec == 'i':
        return f"{random.randint(0,10)}"
    if spec == 'I':
        return '' if random.randint(0, 2) == 0 else get_val('i')
    if spec == 'f':
        return f"{random.random() * 10:0.1f}"
    if spec == 'F':
        return '' if random.randint(0, 2) == 0 else get_val('f')
    if spec.lower() == 'n':
        i = random.randint(0, 2) if spec == 'N' else random.randint(0,1)
        if i == 0:
            return get_val('i')
        if i == 1:
            return get_val('f')
        return ''
    if spec == 's':
        return "abcdefghijklmnopqrstuvwxyz"[random.randint(0, 25)]
    if spec == 'S':
        return '' if random.randint(0, 2) == 0 else get_val('s')
    if spec == 'a':
        return get_val("iIfFnNsS"[random.randint(0, 7)])
    raise ValueError(f"Don't understand colspec '{spec}'.")


def to_base(n, b):
    return "a" if not n else (
        to_base(n // b, b).lstrip("a")
        + "abcdefghijklmnopqrstuvwxyz"[n % b]
    )


p = argparse.ArgumentParser(description="Generate random CSV")
p.add_argument('-c', metavar='spec', required=True, dest='col_spec', help='Col spec as a string. i=int, I=int and nulls, f=float, F=float and nulls, n=int or float, N=int, float, or nulls, s=string, S=string or nulls, a=Anything,')
p.add_argument('-r', metavar='num', type=int, default=10, dest='num_rows', help='Number of rows')
args = p.parse_args()

args.col_spec = list(args.col_spec)

print(','.join([f"c{to_base(x, 26)}" for x in range(len(args.col_spec))]))
for _ in range(args.num_rows):
    print(','.join([get_val(spec) for spec in args.col_spec]))
    pass
