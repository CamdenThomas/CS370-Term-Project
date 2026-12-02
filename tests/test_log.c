/* The src label's two spellings (include/common/log.h): every label survives a round trip
 * through its name, and nothing else parses as a label. */
#include "check.h"
#include "common/log.h"

int main(void)
{
    for (data_src_t s = SRC_LIVE; s <= SRC_SYNTH; s++)
        CHECK(log_src_parse(log_src_name(s)) == s, "a label's name parses back to it");
    CHECK(log_src_parse("invalid") == SRC_INVALID, "the invalid label's name is no label");
    CHECK(log_src_parse("") == SRC_INVALID, "empty is no label");
    CHECK(log_src_parse("LIVE") == SRC_INVALID, "case matters, as in every record");
    CHECK(log_src_parse("live ") == SRC_INVALID, "no trailing space");
    return failures == 0 ? 0 : 1;
}
