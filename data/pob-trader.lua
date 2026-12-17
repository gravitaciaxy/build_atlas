-- Build Atlas. Installed on request inside TradeQuery:TradeQuery in desktop PoB 2.
-- Use the Trader's own queue, session and rate limiter. No HTTP or login code here.
do
    local queue = self.tradeQueryRequests
    local dir = GetScriptPath() .. "/BuildAtlasTrader/"
    local job, last, nextPoll, nextBeat = nil, nil, 0, 0
    local function write(name, data)
        local tmp = dir .. name .. ".tmp"
        local f = io.open(tmp, "wb")
        if not f then return end
        f:write(dkjson.encode(data))
        f:close()
        os.remove(dir .. name)
        os.rename(tmp, dir .. name)
    end
    local function finish(batch, err)
        if job ~= batch then return end
        job = nil
        if os.time() <= batch.expires then
            write(batch.id .. ".json", {id=batch.id, rows=batch.rows, error=err})
        end
    end
    local function advance(batch)
        if job ~= batch or os.time() > batch.expires then return end
        if not main.api.authToken then return finish(batch, "login") end
        local i = #batch.rows + 1
        local q = batch.queries[i]
        if not q then return finish(batch) end
        local raw = dkjson.encode({query=q, sort={["statgroup.0"]="desc"}})
        local function complete(result, err)
            if job ~= batch then return end
            local row = {time=os.time(), items={}}
            if err and err ~= "No Matching Results Found" then
                return finish(batch, main.api.authToken and "failed" or "login")
            elseif batch.verify then
                row.search = result and result.id
                row.ids = result and result.result or {}
                row.total = result and result.total
            else
                for n, item in ipairs(result or {}) do
                    if n > 10 then break end
                    row.items[n] = {id=item.id, seller=item.trader, amount=item.amount,
                        currency=item.currency, text=item.item_string, weight=tonumber(item.weight)}
                end
            end
            batch.rows[i] = row
            advance(batch)
        end
        if batch.verify then
            queue:PerformSearch("poe2", batch.league, raw, complete)
        else
            queue:SearchWithQuery("poe2", batch.league, raw, complete)
        end
    end
    local function poll()
        local now = os.time()
        if job and now >= job.expires - 2 then finish(job, "timeout") end
        if job and not main.api.authToken then finish(job, "login") end
        if job and not main.onFrameFuncs.TradeQueryRequests then queue:ProcessQueue() end
        if now < nextPoll then return end
        nextPoll = now + 1
        if now >= nextBeat then
            nextBeat = now + 4
            write("status.json", {time=now, state=main.api.authToken and "ready" or "login", supplies=true})
        end
        if job then return end
        local file = io.open(dir .. "request.json", "rb")
        if not file then return end
        local raw = file:read(131073)
        file:close()
        if not raw or #raw > 131072 then return end
        local batch = dkjson.decode(raw)
        if type(batch) ~= "table" or type(batch.id) ~= "string" or #batch.id ~= 32
            or not batch.id:match("^%x+$") or batch.id == last
            or type(batch.expires) ~= "number" or batch.expires < now or batch.expires > now + 90
            or type(batch.league) ~= "string" or #batch.league > 400
            or type(batch.queries) ~= "table" or #batch.queries < 1 or #batch.queries > 4 then return end
        for _, query in ipairs(batch.queries) do
            -- Magic items are limited to a named flask or charm base.
            -- Existing weighted rare searches keep the same restrictions.
            local rarity = query.filters.type_filters.filters.rarity.option
            local supply = rarity == "magic" and type(query.type) == "string" and #query.type <= 96
                and (query.type:match(" Flask$") or query.type:match(" Charm$"))
            if query.status.option ~= "securable" or query.stats[1].type ~= "weight"
                or not (rarity == "rare" or supply)
                or not query.filters.trade_filters.filters.price.max then return end
        end
        -- Only one PoB window may consume a request.
        if not os.remove(dir .. "request.json") then return end
        job, last, batch.rows = batch, batch.id, {}
        main.api:ValidateAuth(function(valid, updateSettings)
            if not valid then return finish(batch, "login") end
            if updateSettings then main.api:UpdateMain() end
            advance(batch)
        end)
    end
    main.onFrameFuncs.BuildAtlasTrader = function()
        if not pcall(poll) and job then finish(job, "failed") end
    end
end
