``asv`` can now be installed without a C++ compiler.
Step detection then uses a pure Python version of ``_rangemedian``.
It gives the same results and is faster than the previous fallback.
Wheels still include the compiled extension.
