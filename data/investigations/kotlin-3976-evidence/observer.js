// Explicit observer for the selected Kotlin/JS 1.9.21 IR fixture, not a general
// Kotlin/JS runtime adapter. Inject inside the bundle before its main call.
var __coroKotlinProbe = (function () {
  var fs = require('node:fs');
  var path = require('node:path');
  var directory = process.env.COROPERF_KOTLIN_OUT;
  var objects = new WeakMap();
  var creations = new WeakMap();
  var emitted = new WeakSet();
  var active = [];
  var events = [];
  var semantic = [];
  var sequence = 0;
  var eventSequence = 0;
  var repaired = process.env.KOTLIN_ENTRY_REPAIR === '1';
  function identity(value) {
    if (value == null) return null;
    if (typeof value !== 'object' && typeof value !== 'function') throw Error('Non-object identity');
    if (!objects.has(value)) objects.set(value, 'object-' + (++sequence));
    return objects.get(value);
  }
  function stamp() { return process.hrtime.bigint().toString(); }
  function stack() { return new Error().stack.split('\n').slice(2); }
  function emit(kind, fields) {
    events.push(Object.assign({kind: kind, timestamp_ns: stamp(), thread_id: '1',
      observer_sequence: ++eventSequence}, fields));
  }
  function record(name, error, fields) {
    var owner = active.length ? active[active.length - 1] : null;
    var observation = Object.assign({event: name, timestamp_ns: stamp(),
      failure_id: identity(error), active_coroutine_id: identity(owner)}, fields);
    semantic.push(observation);
    if (owner) emit('sample', Object.assign({raw_id: identity(owner), label: name,
      sample_kind: 'diagnostic', frames: stack()}, observation));
  }
  function created(instance, role, completion) {
    creations.set(instance, {raw_id: identity(instance), role: role,
      completion_id: identity(completion), timestamp_ns: stamp(), frames: stack(),
      parent_raw_id: active.length ? identity(active[active.length - 1]) : null});
  }
  function activate(instance) {
    var item = creations.get(instance);
    if (!item) throw Error('Selected coroutine has no constructor observation');
    if (!emitted.has(instance)) {
      events.push(Object.assign({kind: 'create', thread_id: '1',
        parent_status: item.parent_raw_id ? 'linked' : 'root',
        creator_evidence: item.parent_evidence || 'observed-selected-activation'}, item));
      emitted.add(instance);
    }
    active.push(instance);
    emit('enter', {raw_id: identity(instance), role: item.role});
  }
  function installStateMachine(ctor) {
    var prototype = protoOf(ctor);
    var original = prototype.doResume_5yljmg_k$;
    if (typeof original !== 'function') throw Error('Missing selected doResume');
    prototype.doResume_5yljmg_k$ = function () {
      activate(this);
      var terminal = true;
      try {
        var outcome = original.apply(this, arguments);
        terminal = outcome !== get_COROUTINE_SUSPENDED();
        return outcome;
      } catch (error) {
        record('state_machine_throw', error, {role: creations.get(this).role});
        throw error;
      } finally {
        emit('leave', {raw_id: identity(this), role: creations.get(this).role});
        if (active.pop() !== this) throw Error('Observer activation mismatch');
        if (terminal) emit('exit', {raw_id: identity(this), role: creations.get(this).role});
      }
    };
    // The launch lambda's template is created by main; its executing copy is
    // constructed by the dispatcher. Keep the explicit template-to-copy bridge.
    var make = prototype.create_rcuf4x_k$;
    if (typeof make === 'function') {
      prototype.create_rcuf4x_k$ = function () {
        var result = make.apply(this, arguments);
        var origin = creations.get(this), copy = creations.get(result);
        if (origin && copy) {
          copy.parent_raw_id = origin.parent_raw_id;
          copy.parent_evidence = 'selected-compiler-lambda-copy';
          record('lambda_copy', null, {template_id: identity(this), copy_id: identity(result),
            parent_raw_id: origin.parent_raw_id});
        }
        return result;
      };
    }
  }
  var resume = protoOf(CancellableContinuationImpl).resumeWith_dtxwbr_k$;
  protoOf(CancellableContinuationImpl).resumeWith_dtxwbr_k$ = function (result) {
    var failure = Result__exceptionOrNull_impl_p6xea9(result);
    record('resume_submit', failure, {continuation_id: identity(this),
      delegate_id: identity(this.delegate_1),
      delegate_is_state_machine: this.delegate_1 instanceof CoroutineImpl,
      delegate_is_dispatched: this.delegate_1 instanceof DispatchedContinuation});
    try {
      var returned = resume.call(this, result);
      record('resume_returned', failure, {continuation_id: identity(this)});
      return returned;
    } catch (error) {
      record('resume_threw', error, {continuation_id: identity(this)});
      throw error;
    }
  };
  var entry = get_EmptyContinuation();
  var entryResume = entry.resumeWith_dtxwbr_k$;
  entry.resumeWith_dtxwbr_k$ = function (result) {
    var failure = Result__exceptionOrNull_impl_p6xea9(result);
    record('entry_completion', failure, {completion_id: identity(this),
      empty_context: this.get_context_h02k06_k$() === EmptyCoroutineContext_getInstance()});
    if (failure && repaired) {
      record('entry_scheduled', failure, {completion_id: identity(this)});
      setTimeout(function () {
        record('entry_async_throw', failure, {completion_id: identity(entry)});
        entryResume.call(entry, result);
      }, 0);
      return Unit_getInstance();
    }
    try { return entryResume.call(this, result); }
    catch (error) {
      record('entry_sync_throw', error, {completion_id: identity(this)});
      throw error;
    }
  };
  process.on('uncaughtExceptionMonitor', function (error, origin) {
    record('host_uncaught', error, {origin: origin});
  });
  process.on('exit', function (code) {
    if (!directory) throw Error('COROPERF_KOTLIN_OUT is required');
    fs.mkdirSync(directory, {recursive: true});
    events.sort(function (a, b) {
      var x = BigInt(a.timestamp_ns), y = BigInt(b.timestamp_ns);
      return x < y ? -1 : x > y ? 1 : 0;
    });
    fs.writeFileSync(path.join(directory, 'events.json'), JSON.stringify({
      schema: 'corostitch.events/v1', producer: {name: 'selected-kotlin-1.9.21-js-observer',
        frame_order: 'leaf_to_root', clock: 'monotonic-ns', process_id: String(process.pid),
        identity_domain: 'kotlin-js-state-machine'}, events: events}, null, 2) + '\n');
    fs.writeFileSync(path.join(directory, 'semantic.json'), JSON.stringify({
      exit_code: code, repair_control: repaired, observations: semantic,
      active_at_exit: active.map(identity)}, null, 2) + '\n');
  });
  installStateMachine($mainCOROUTINE$0);
  installStateMachine(main$slambda);
  global.coroPerfKotlinEvent = function (name, failure) { record(name, failure, {}); };
  return {created: created, record: record};
})();
