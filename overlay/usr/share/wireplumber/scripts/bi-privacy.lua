-- Nobody records before the user has said yes.
--
-- An app that records gets connected to a microphone by WirePlumber. This hook comes just
-- before that. While there is no answer the app stays unconnected and hears nothing; once
-- the answer is yes, WirePlumber connects it as if nothing had happened.
--
-- Every recording asks for itself, through a metadata table called bi-privacy. Its rows
-- belong to the node that records; the serial number tells apart two nodes that got the
-- same number one after the other.
--   ask.microphone      "77 1234 5678 pipewire-pulse": serial, process of the connection,
--                       process it says it is, language it speaks
--   answer.microphone   "77 allow" or "77 block"
-- src/bi_privacy/agent.py is at the other end, and remembers what the user said.
--
-- This keeps honest apps from listening without asking. It is no wall against a program
-- that attacks the user's own session, as WirePlumber itself belongs to that session.

lutils = require ("linking-utils")
log = Log.open_topic ("s-bi-privacy")

Script.async_activation = true

local table_ = ImplMetadata ("bi-privacy")
local answers = {}      -- serial -> kind -> "asked", "allow" or "block"

local clients = ObjectManager { Interest { type = "client" } }
local nodes = ObjectManager { Interest { type = "node" } }

local function rescan ()
  local source = Plugin.find ("standard-event-source")
  if source then
    source:call ("push-event", "rescan-for-linking", nil, nil)
  end
end

-- A recording may be seen here before the app behind it. It is held until then.
clients:connect ("object-added", function () rescan () end)
nodes:connect ("object-removed", function (_, node)
  local serial = node.properties ["object.serial"]
  if serial and answers [serial] then
    answers [serial] = nil
    table_:set (node ["bound-id"], nil, nil, nil)
  end
end)

-- What is recorded.
local function kind_of (target)
  local class = target ["media.class"] or ""
  if class:find ("Video") then
    -- "Video/Source" is a camera. "Stream/Output/Video" is a shared screen or window. Whoever
    -- the user has shared it with gets it through the portal, which the agent always allows.
    -- Nobody else may look on.
    local api = target ["device.api"]
    if api == "v4l2" or api == "libcamera" or target ["media.role"] == "Camera" then
      return "camera"
    end
    return "screen"
  elseif class:find ("^Audio/Source") or class == "Audio/Duplex" then
    return "microphone"
  end
  return "sound"
end

SimpleEventHook {
  name = "linking/bi-privacy",
  after = { "linking/find-defined-target", "linking/find-default-target", "linking/find-best-target",
            "linking/find-filter-target", "linking/get-filter-from-target" },
  before = "linking/prepare-link",
  interests = {
    EventInterest {
      Constraint { "event.type", "=", "select-target" },
    },
  },
  execute = function (event)
    local _, _, si, props, _, target = lutils:unwrap_select_target_event (event)
    if not target or props ["item.node.direction"] ~= "input" then
      return
    end
    local kind = kind_of (target.properties)
    local id = tonumber (props ["client.id"] or "")
    if not id then
      return  -- made by PipeWire itself
    end
    local client = clients:lookup { Constraint { "bound-id", "=", id, type = "gobject" } }
    local node = si:get_associated_proxy ("node")
    local serial = node and node.properties ["object.serial"]
    if client and serial then
      answers [serial] = answers [serial] or {}
      if answers [serial] [kind] == "allow" then
        return
      end
      if not answers [serial] [kind] then
        answers [serial] [kind] = "asked"
        table_:set (node ["bound-id"], "ask." .. kind, "Spa:String", string.format ("%s %d %d %s", serial,
            tonumber (client.properties ["pipewire.sec.pid"] or "") or 0,
            tonumber (client.properties ["application.process.id"] or "") or 0,
            (client.properties ["client.api"] or "native"):gsub ("[^%w-]", "")))
      end
    end
    log:info (si, "holding back a recording: " .. kind)
    event:stop_processing ()
  end
}:register ()

SimpleEventHook {
  name = "linking/bi-privacy-answered",
  interests = {
    EventInterest {
      Constraint { "event.type", "=", "metadata-changed" },
      Constraint { "metadata.name", "=", "bi-privacy" },
      Constraint { "event.subject.key", "matches", "answer.*" },
    },
  },
  execute = function (event)
    local props = event:get_properties ()
    local kind = props ["event.subject.key"]:sub (#"answer." + 1)
    local serial, word = (props ["event.subject.value"] or ""):match ("^(%d+) (%l+)$")
    if serial and answers [serial] and answers [serial] [kind] then
      answers [serial] [kind] = word
      rescan ()
    end
  end
}:register ()

table_:activate (Features.ALL, function (_, error)
  if error then
    Script:finish_activation_with_error ("cannot make the table bi-privacy: " .. tostring (error))
    return
  end
  clients:activate ()
  nodes:activate ()
  Script:finish_activation ()
end)
