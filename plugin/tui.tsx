// Copyright (C) 2026 Sivas
// SPDX-License-Identifier: GPL-3.0-or-later
// This file is part of trp. See COPYING for the full license text.

/**
 * trp voice — OpenCode TUI plugin.
 *
 * Adds a microphone control to the right end of the prompt footer. Recording,
 * Whisper transcription and Turkish→English translation all happen inside
 * `trp --voice`; this plugin only starts/stops the process and inserts the
 * English result at the prompt cursor.
 */

import { Plugin } from "@opencode/plugin/tui"
import { Show, createSignal } from "solid-js"
import { createVoiceController, insertTranslation } from "./voice.js"

type VoiceState = "idle" | "recording" | "transcribing"
type Route =
  | { type: "home"; location?: { directory?: string } }
  | { type: "session"; sessionID: string }
  | { type: "plugin"; id: string }

export default Plugin.define({
  id: "trp.voice",
  setup(context) {
    const [state, setState] = createSignal<VoiceState>("idle")
    let recordedEditor: any
    let recordedRoute: Route | undefined

    function toast(variant: "info" | "success" | "warning" | "error", message: string) {
      context.ui.toast.show({ title: "trp voice", message, variant, duration: 6000 })
    }

    const controller = createVoiceController({
      trpPath:
        typeof context.options.trpPath === "string" && context.options.trpPath
          ? context.options.trpPath
          : undefined,
      onState: (next) => setState(next as VoiceState),
      onError: (message) => toast("error", message),
    })

    function sameRoute(route: Route | undefined) {
      const current = context.ui.router.current() as Route & { location?: { directory?: string } }
      if (route?.type === "session") {
        return current.type === "session" && current.sessionID === route.sessionID
      }
      if (route?.type === "home") {
        return current.type === "home" && route.location?.directory === current.location?.directory
      }
      return false
    }

    async function stopAndInsert() {
      const editor = recordedEditor
      const route = recordedRoute
      recordedEditor = undefined
      recordedRoute = undefined

      let text: string
      try {
        text = await controller.stop()
      } catch (error: any) {
        if (!error?.cancelled) {
          toast("error", error instanceof Error ? error.message : String(error))
        }
        return
      }
      if (!text) return

      if (sameRoute(route)) {
        if (
          insertTranslation(editor, text) ||
          insertTranslation(context.renderer.currentFocusedEditor, text)
        ) {
          context.renderer.requestRender()
          return
        }
      }
      // The prompt was closed or the session changed. Keep the translation
      // rather than dropping it silently.
      void context.ui.dialog.alert({ title: "Voice translation", message: text })
    }

    function cancel() {
      recordedEditor = undefined
      recordedRoute = undefined
      controller.cancel()
    }

    function start() {
      const editor = context.renderer.currentFocusedEditor
      if (!editor || editor.isDestroyed) {
        toast("warning", "Önce prompt alanına odaklan.")
        return
      }
      recordedEditor = editor
      recordedRoute = context.ui.router.current() as Route
      if (!controller.start()) {
        recordedEditor = undefined
        recordedRoute = undefined
        return
      }
      // A footer click must not leave the editor without a cursor.
      editor.focus?.()
    }

    async function toggle() {
      if (controller.state === "recording") {
        await stopAndInsert()
        return
      }
      if (controller.state === "transcribing") return
      start()
    }

    context.ui.slot({
      append: "prompt.footer",
      render: (props) => (
        <Show when={props.mode === "normal"}>
          <box
            flexShrink={0}
            paddingLeft={1}
            onMouseUp={(event: { button: number; stopPropagation: () => void }) => {
              if (event.button !== 0) return
              event.stopPropagation()
              void toggle()
            }}
          >
            <text
              fg={
                state() === "recording"
                  ? context.theme.text.feedback.error.base
                  : state() === "transcribing"
                    ? context.theme.hue.accent[500]
                    : context.theme.text.muted
              }
              wrapMode="none"
            >
              {state() === "recording" ? "● rec" : state() === "transcribing" ? "… en" : "mic"}
            </text>
          </box>
        </Show>
      ),
    })

    context.keymap.layer(() => ({
      commands: [
        {
          id: "trp.voice.toggle",
          title: "Dictate Turkish → English",
          description: "Record Turkish speech and insert the English translation at the prompt cursor",
          group: "trp",
          bind:
            typeof context.options.voiceKeybind === "string" && context.options.voiceKeybind
              ? context.options.voiceKeybind
              : "<leader>v",
          palette: true,
          run: () => {
            void toggle()
          },
        },
      ],
    }))

    context.keymap.layer(() => ({
      enabled: () => state() === "recording",
      commands: [
        {
          id: "trp.voice.cancel",
          title: "Cancel voice recording",
          group: "trp",
          bind: "escape",
          run: () => cancel(),
        },
      ],
    }))

    return () => controller.dispose()
  },
})
