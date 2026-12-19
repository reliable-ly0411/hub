#include <stdio.h>
#include <string.h>
#include <stdlib.h>
#include <assert.h>
#include <SDL3/SDL.h>
#include "keyboard_sdk.h"
#include "input_events.h"
static unsigned pasted, injected, correct;
static const char *expect;
bool sc_controller_push_msg(struct sc_controller *controller,
                            const struct sc_control_msg *msg) {
    (void)controller;
    if (msg->type == SC_CONTROL_MSG_TYPE_SET_CLIPBOARD) {
        assert(msg->set_clipboard.paste &&
               msg->set_clipboard.sequence == SC_SEQUENCE_INVALID);
        pasted++;
        if (!strcmp(msg->set_clipboard.text, expect))
            correct++;
        free(msg->set_clipboard.text);
    } else if (msg->type == SC_CONTROL_MSG_TYPE_INJECT_TEXT) {
        injected++;
        free(msg->inject_text.text);
    } else {
        abort();
    }
    return true;
}
static void event(struct sc_keyboard_sdk *kb, const char *text) {
    struct sc_text_event e = {.text = text};
    kb->key_processor.ops->process_text(&kb->key_processor, &e);
}
int main(int argc, char **argv) {
    (void)argv;
    struct sc_keyboard_sdk kb;
    sc_keyboard_sdk_init(&kb, NULL, SC_KEY_INJECT_MODE_TEXT, true);
    expect = "中文";
    event(&kb, expect);
    event(&kb, "hello");
    event(&kb, "a");
    event(&kb, "1");
    assert(correct == 1 && pasted == 1 && injected == 3);
    expect = "我用 Redmi K40S 输入中文。";
    event(&kb, expect);
    expect = "你好";
    event(&kb, expect);
    event(&kb, expect);
    assert(correct == 4 && pasted == 4 && injected == 3);
    puts("UTF-8, mixed, repeated phrases and ASCII: PASS");
    if (argc == 1)
        return 0;
    pasted = injected = correct = 0;
    if (!SDL_Init(SDL_INIT_VIDEO))
        return 4;
    SDL_Window *win = SDL_CreateWindow("Redmi 拼音自检 · 不连接手机", 365, 95, 0);
    if (!win || !SDL_StartTextInput(win))
        return 5;
    Uint64 start = SDL_GetTicks();
    Uint64 done = 0;
    while (SDL_GetTicks() - start < 8000 && (!done || SDL_GetTicks() < done)) {
        SDL_Event e;
        if (SDL_WaitEventTimeout(&e, 100)) {
            if (e.type == SDL_EVENT_QUIT)
                break;
            if (e.type == SDL_EVENT_TEXT_INPUT)
                event(&kb, e.text.text);
            if (pasted && !done)
                done = SDL_GetTicks() + 600;
        }
    }
    SDL_DestroyWindow(win);
    SDL_Quit();
    printf("X11 IME: expected=%u, paste=%u, stray_text=%u\n", correct, pasted, injected);
    return (correct == 1 && pasted == 1 && !injected) ? 0 : 2;
}
