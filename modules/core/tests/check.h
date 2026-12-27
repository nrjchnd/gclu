#ifndef GCLU_TEST_CHECK_H
#define GCLU_TEST_CHECK_H

#include <stdio.h>
#include <stdlib.h>

/* Always evaluates condition, including builds that define NDEBUG. */
#define GCLU_CHECK(condition)                                                   \
    do {                                                                        \
        if (!(condition)) {                                                     \
            fprintf(stderr, "CHECK FAILED: %s (%s:%d)\n", #condition,        \
                    __FILE__, __LINE__);                                        \
            fflush(stderr);                                                     \
            exit(EXIT_FAILURE);                                                 \
        }                                                                       \
    } while (0)

#endif
